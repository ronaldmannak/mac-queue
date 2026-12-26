"""Start one queue process against an isolated home with fake probes."""

import os
import runpy
import sys
from pathlib import Path

home = Path(os.environ["TEST_ROOT"])
assert Path.home() == home
q = runpy.run_path(str(Path(__file__).resolve().parents[1] / "bin/mac-queue"))
g = q["main"].__globals__
assert home in g["ROOT"].parents and home in g["CONFIG"].parents


def memory():
    if (home / "probe-error").exists():
        raise RuntimeError("simulated probe error")
    return (
        1 if (home / "low").exists() else 125,
        3 if (home / "pressure").exists() else 95,
    )


g.update(POLL=0.06, original_mask=os.umask(0o077), memory=memory)
g["processes"] = lambda: {11: (1, "xctest", "test")} if (home / "busy").exists() else {}
try:
    sys.exit(q["main"]())
except (ValueError, RuntimeError, OSError):
    sys.exit(125)
