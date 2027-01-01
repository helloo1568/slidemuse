"""Page Spec renderer discovery. Keep host lookups replaceable for diagnostics."""

import shutil

import render_host
from render_host import (
    environment_key,
    file_identity,
    font_directories,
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


def fingerprint():
    return render_host.fingerprint(directories=font_directories, which=shutil.which)


def font_preflight(presentation, backend):
    return render_host.font_preflight(presentation, backend, list_fonts=installed_font_families)
