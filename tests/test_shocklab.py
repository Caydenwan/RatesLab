"""The website's shock lab must reproduce the Python IRRBB and hedge results exactly."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / 'web' / 'data' / 'site.json'


@pytest.mark.skipif(shutil.which('node') is None or not SITE.exists(), reason='needs node and web/data/site.json')
def test_browser_engine_matches_python():
    if 'shocklab' not in json.loads(SITE.read_text()):
        pytest.skip('site.json predates the shock lab')
    out = subprocess.run(['node', str(ROOT / 'tests' / 'shocklab_check.js')], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
