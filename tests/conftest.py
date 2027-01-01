import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

# The local engine also supports the original scripts/slidemuse.py invocation.
# Tests importing "slidemuse" must exercise the repository's unified CLI.
ROOT = str(SCRIPTS_DIR.parent)
if ROOT in sys.path:
    sys.path.remove(ROOT)
sys.path.insert(0, ROOT)

# The local engine suite has an independent module search path. Run it through
# test_local_engine.py, or explicitly with --confcutdir=tests/local_engine.
collect_ignore = ["local_engine"]
