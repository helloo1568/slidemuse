"""Use the test runner's installed dependencies in offline bootstrap fixtures."""

import sys
import sysconfig
import venv
from pathlib import Path


class OfflineRuntime(venv.EnvBuilder):
    def __init__(self, **kwargs):
        # The installer normally enables pip. These tests simulate that step.
        super().__init__(with_pip=False, system_site_packages=True)

    def post_setup(self, context):
        # system_site_packages inherits the base Python, skipping an outer venv.
        # Add its packages after the fixture's own SDK, only in this child.
        if sys.prefix != sys.base_prefix:
            packages = Path(sysconfig.get_path("purelib"))
            target = Path(context.env_dir) / packages.relative_to(sys.prefix)
            (target / "test-dependencies.pth").write_text(str(packages) + "\n", encoding="utf-8")
