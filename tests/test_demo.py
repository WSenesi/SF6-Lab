from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / ".deps/python"))
try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None

from sf6lab.demo import run_demo
from sf6lab.transport import read_json


@unittest.skipIf(LuaRuntime is None, "lupa unavailable; install pinned test dependency")
class DemoTests(unittest.TestCase):
    def test_command_lua_core_trace_and_report_with_no_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_demo(ROOT, Path(tmp))
            self.assertEqual(result["evidence"], "mock")
            self.assertTrue(result["p1_unchanged"])
            self.assertTrue(result["input_released"])
            trace = read_json(Path(result["trace"]))
            self.assertEqual(trace["metadata"]["purpose"], "Lua scheduling and file protocol demo; no SF6 mechanics")
            self.assertEqual([sample["requested_mask"] for sample in trace["samples"]], [16, 16, 0, 0])
            self.assertIn("Evidence: mock", Path(result["report"]).read_text(encoding="utf-8"))
            # Subsequent demos keep the first run's evidence, not overwrite it.
            another = run_demo(ROOT, Path(tmp))
            self.assertNotEqual(result["run_dir"], another["run_dir"])
            self.assertTrue(Path(result["trace"]).is_file())
