"""WPS uses the Office host key. skill_recovery adds its own WPS binary identity."""

import render_host
from render_host import (
    file_identity,
    fingerprint,
    font_directories,
    font_preflight,
    installed_font_families,
    powerpoint_binary,
)

__all__ = [
    "environment_key",
    "file_identity",
    "fingerprint",
    "font_directories",
    "font_preflight",
    "installed_font_families",
    "powerpoint_binary",
]


def environment_key(snapshot, backend):
    return render_host.environment_key(snapshot, "powerpoint" if backend == "wps" else backend)
