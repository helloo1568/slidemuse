"""Run in a separate process so same-named modules stay with their engine."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts/engine"), str(ROOT / "scripts")]


@pytest.fixture(autouse=True, scope="session")
def local_environment(tmp_path_factory):
    root = tmp_path_factory.mktemp("engine")
    with pytest.MonkeyPatch.context() as context:
        context.setenv("SLIDEMUSE_PPT_HOME", str(root / "home"))
        context.setenv("SLIDEMUSE_PPT_DEPS", str(root / "deps"))
        context.setenv("SLIDEMUSE_FONT_LIBRARY", str(ROOT / "resources/fonts"))
        context.setenv("SLIDEMUSE_OFFLINE", "1")
        yield
