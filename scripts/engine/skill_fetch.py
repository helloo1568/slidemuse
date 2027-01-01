"""Fetch exactly the third-party objects pinned by the shipped manifest."""

from __future__ import annotations

import http.client
import os
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import contextmanager

from skill_offline import digest, progress

ORIGIN = os.getenv("SLIDEMUSE_PPT_MIRROR", "").rstrip("/") + "/"
LABELS = ("识字模型和通用组件", "适配当前系统的组件")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


@contextmanager
def exclusive(path):
    """Serialize partial-file writers. OS releases the lock even after a crash."""
    with path.open("a+b") as stream:
        if not stream.tell():
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError(
                "另一个安装任务正在下载同一组件，请等待该任务完成。"
            ) from exc
        yield


def transfer(client, url, part, total, stats, deadline, label, stop, *, timeout=35):
    start = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": "Slidemuse-PPT/1", "Accept-Encoding": "identity"}
    if start:
        headers["Range"] = f"bytes={start}-"
    request = urllib.request.Request(url, headers=headers)
    with client.open(request, timeout=timeout) as remote:
        if stop is not None and stop.is_set():
            raise CancelledError()
        if remote.status == 200:
            # A proxy may ignore Range. A complete response replaces the prefix.
            start = 0
        elif (
            remote.status != 206
            or remote.headers.get("Content-Range")
            != f"bytes {start}-{total - 1}/{total}"
        ):
            raise ValueError("服务器返回的续传位置有误")
        length = remote.headers.get("Content-Length")
        if (length is not None and length != str(total - start)) or remote.headers.get(
            "Content-Encoding", "identity"
        ) != "identity":
            raise ValueError("下载文件长度或格式不符")
        with part.open("ab" if start else "wb") as target:
            if target.tell() != start:
                raise ValueError("续传文件已改变")
            last = time.monotonic()
            while target.tell() < total:
                if stop is not None and stop.is_set():
                    # Keep the prefix. Cancellation is neither a retry nor corruption.
                    raise CancelledError()
                now = time.monotonic()
                if now > deadline:
                    raise TimeoutError("下载超时")
                block = remote.read(min(128 * 1024, total - target.tell()))
                if not block:
                    raise EOFError("传输中断")
                target.write(block)
                stats["downloaded_bytes"] += len(block)
                if now - last >= 10:
                    progress(f"{label}已下载 {target.tell() * 100 // total}%。")
                    last = now


def acquire(folder, meta, stats, *, label="组件", stop=None, font_origin=None):
    sha = meta["sha256"]
    total = meta["bytes"]
    if font_origin:
        from skill_font_cloud import ORIGIN as fonts

        if font_origin != fonts or total > (32 << 20):
            raise ValueError("扩展字库来源或长度不符合清单")
    if not re.fullmatch("[0-9a-f]{64}", sha) or not 0 < total <= 150_000_000:
        raise ValueError("组件清单无效。")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    ready = folder / (sha + ".bin")
    part = ready.with_suffix(".part")
    lock = ready.with_suffix(".lock")
    if any(p.is_symlink() for p in (ready, part, lock)):
        raise ValueError("组件缓存路径异常。")
    with exclusive(lock):
        if ready.is_file() and ready.stat().st_size == total and digest(ready) == sha:
            stats["cached_parts"] += 1
            return ready
        from skill_runtime import offline

        if offline() or not (font_origin or ORIGIN.startswith("https://")):
            raise ValueError("离线模式或未配置 HTTPS 组件镜像。")
        client = urllib.request.build_opener(NoRedirect)
        deadline = time.monotonic() + (120 if font_origin else 900)
        reason = "网络中断"
        for attempt, delay in enumerate((0, 1) if font_origin else (0, 1, 3, 6)):
            if stop is not None and stop.is_set():
                raise CancelledError()
            if time.monotonic() > deadline:
                break
            if attempt:
                progress(f"正在重试下载{label}。")
                if stop is None:
                    time.sleep(delay)
                elif stop.wait(delay):
                    raise CancelledError()
                stats["retries"] += 1
            if part.exists() and part.stat().st_size > total:
                part.unlink()
            try:
                if not part.exists() or part.stat().st_size < total:
                    transfer(
                        client,
                        (font_origin or ORIGIN) + sha + ".bin",
                        part,
                        total,
                        stats,
                        deadline,
                        label,
                        stop,
                        **({"timeout": 12} if font_origin else {}),
                    )
                if part.stat().st_size != total or digest(part) != sha:
                    part.unlink(missing_ok=True)
                    raise ValueError("文件完整性校验失败")
                os.replace(part, ready)
                return ready
            except urllib.error.HTTPError as exc:
                exc.close()
                reason = f"HTTP {exc.code}"
                if exc.code == 416:
                    part.unlink(missing_ok=True)
                elif exc.code in (401, 403, 404):
                    break
            except ValueError as exc:
                part.unlink(missing_ok=True)
                reason = str(exc)
            except (OSError, EOFError, http.client.HTTPException) as exc:
                if (
                    isinstance(exc, (PermissionError, FileNotFoundError))
                    or getattr(exc, "errno", None) == 28
                ):
                    raise
                reason = type(exc).__name__
        if font_origin:
            raise ValueError(f"扩展字体下载未完成（{reason}）")
        raise ValueError(
            f"未能从指定镜像 取得完整的{label}（{reason}）。请检查网络及任务下载权限，原安装已保留。"
        )


def acquire_parts(folder, parts, stats):
    """Download the common and platform archives together. Keep manifest order."""
    if len(parts) == 1:
        return [acquire(folder, parts[0], stats)]
    if len(parts) != len(LABELS) or parts[0]["sha256"] == parts[1]["sha256"]:
        raise ValueError("安装组件清单异常。")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = folder / "components.lock"
    if lock.is_symlink():
        raise ValueError("组件缓存路径异常。")
    # One installer owns the pair. Two installers must not each take one file.
    with exclusive(lock):
        counters = [
            {"downloaded_bytes": 0, "cached_parts": 0, "retries": 0} for _ in parts
        ]
        stop = threading.Event()
        for label, meta in zip(LABELS, parts):
            progress(f"正在准备{label}（{meta['bytes'] / 1e6:.1f} MB）。")

        def download(index):
            try:
                path = acquire(
                    folder,
                    parts[index],
                    counters[index],
                    label=LABELS[index],
                    stop=stop,
                )
                source = (
                    "已复用本机缓存" if counters[index]["cached_parts"] else "已下载"
                )
                progress(f"{LABELS[index]}{source}，校验通过。")
                return path
            except BaseException:
                stop.set()
                raise

        try:
            # The main thread does one transfer. Constrained hosts may not
            # permit even one extra worker, in which case use the same locks
            # and checks sequentially. Never retry a failed transfer here.
            with ThreadPoolExecutor(max_workers=1) as pool:
                try:
                    system = pool.submit(download, 1)
                except RuntimeError:
                    progress("当前环境将依次准备两份组件。")
                    return [download(0), download(1)]
                try:
                    common = download(0)
                except CancelledError:
                    system.result()  # Report the actual failure of the other transfer.
                    raise
                return [common, system.result()]
        finally:
            # The executor has joined both writers, even after an error.
            for counts in counters:
                for key, count in counts.items():
                    stats[key] += count
