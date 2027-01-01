"""Bounded render commands with this engine's Office cleanup policy."""

from functools import partial
from pathlib import Path

import render_worker
from render_worker import (
    OPTIONS,
    diagnostics,
    rendering_options,
    validate_options,
)

__all__ = ["OPTIONS", "cleanup_powerpoint", "diagnostics", "execute", "rendering_options", "validate_options"]

cleanup_powerpoint = partial(
    render_worker.cleanup_powerpoint, script=Path(__file__).with_name("cleanup_powerpoint.ps1")
)


def execute(command, *, label, retry_safe=True, powerpoint_marker=None):
    return render_worker.run_renderer(
        command,
        label=label,
        retry_safe=retry_safe,
        powerpoint_marker=powerpoint_marker,
        cleanup_powerpoint=cleanup_powerpoint,
        error_suffix=" Saved build remains resumable.",
    )
