"""An optional Windows PowerShell helper per command, never shared across tasks."""

from __future__ import annotations

import contextvars
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import contextmanager
from pathlib import Path

_CURRENT = contextvars.ContextVar("slidemuse_office", default=None)


@contextmanager
def session(command):
    """Only reuse the shell. Each render still opens and closes its own deck."""
    if (
        os.name != "nt"
        or command
        not in {
            "build",
            "inspect",
            "probe",
            "layer-check",
            "stabilize",
            "render-proof",
            "probe-length",
            "batch-edit",
            "chapter-links",
        }
        or _CURRENT.get()
    ):
        yield
        return
    worker = _Worker()
    token = _CURRENT.set(worker)
    try:
        yield
    finally:
        _CURRENT.reset(token)
        worker.close()


class _Worker:
    def __init__(self):
        self.process = None
        self.io = None
        self.disabled = False
        self.serial = 0

    def start(self, shell, timeout):
        path = Path(__file__).resolve().parents[1] / "data/render_series.ps1"
        if not path.is_file():
            return False
        try:
            self.process = subprocess.Popen(
                [shell, "-NoProfile", "-NonInteractive", "-File", str(path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self.io = ThreadPoolExecutor(max_workers=1)
            line = self.io.submit(self.process.stdout.readline).result(
                timeout=min(timeout, 30)
            )
            if line.strip() == b"SlideMuse/1":
                return True
        except (OSError, RuntimeError, FutureTimeout):
            pass
        # Execution policy, host version or a missing helper: before any deck
        # was submitted the original one-shot renderer is always safe.
        self.close(abort=True)
        return False

    def exchange(self, packet):
        self.process.stdin.write(packet)
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())

    def close(self, abort=False):
        self.disabled = True
        proc = self.process
        if proc is None:
            return
        self.process = None
        try:
            if abort and proc.poll() is None:
                proc.kill()
            proc.stdin.close()
            proc.wait(timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=8)
        finally:
            if self.io:
                self.io.shutdown(wait=True)
            proc.stdout.close()

    def render(self, shell, request, marker, timeout):
        from render_process import cleanup_powerpoint

        if self.disabled or (not self.process and not self.start(shell, timeout)):
            return False
        self.serial += 1
        packet = (
            json.dumps({"id": self.serial, **request}, ensure_ascii=True).encode(
                "ascii"
            )
            + b"\n"
        )
        try:
            response = self.io.submit(self.exchange, packet).result(timeout=timeout)
            if (
                not isinstance(response, dict)
                or response.get("id") != self.serial
                or type(response.get("ok")) is not bool
            ):
                raise ValueError("Unexpected Office response")
        except (OSError, FutureTimeout, ValueError) as exc:
            self.close(abort=True)
            reason = cleanup_powerpoint(shell, marker)
            raise RuntimeError(f"PowerPoint helper interrupted. {reason}") from exc
        if not response["ok"]:
            raise RuntimeError(
                "PowerPoint: " + str(response.get("error", "render failed"))
            )
        return True


def export(
    shell,
    deck,
    output,
    width,
    height,
    slides,
    marker,
    proof,
    require_powerpoint=False,
    require_wps=False,
):
    worker = _CURRENT.get()
    if worker is None:
        return False
    from render_process import OPTIONS

    options = OPTIONS.get()
    request = {
        "deck": str(deck),
        "output": str(output),
        "width": width,
        "height": height,
        "slides": ",".join(str(n) for n in slides) if slides is not None else "",
        "marker": str(marker),
        "proof": str(proof) if proof else "",
        "require_powerpoint": require_powerpoint,
        "require_wps": require_wps,
        "measure": options["measure_text"],
    }
    return worker.render(shell, request, marker, options["timeout"])
