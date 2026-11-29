"""Run the full runtime JavaScript unit suite in the normal pytest run."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


def test_runtime_javascript_unit_tests():
    node = shutil.which("node")
    npm = shutil.which("npm")
    jsdom = ROOT / "node_modules/jsdom/lib/api.js"
    if not node or not npm or not jsdom.exists():
        pytest.skip("Run `npm ci` for the Node DOM and coverage dependencies")
    result = subprocess.run(
        [npm, "run", "test:runtime:coverage", "--silent"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-8000:] + result.stderr[-4000:]
