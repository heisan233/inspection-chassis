"""只模拟 docker exec 的参数交接，不调用 Docker 或设备。"""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from inspection_manager.cli import parse_request


ROOT = Path(__file__).resolve().parents[2]


class NavigationCommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.maps = self.root / "site-a" / "mapping" / "maps"
        self.maps.mkdir(parents=True)
        (self.root / "site-b" / "mapping" / "maps").mkdir(parents=True)

    def submit(self, *args, valid=True):
        # 直接载入参数解析函数，避免运行入口中的真实容器检查和桌面程序。
        script = """
set -euo pipefail
source scripts/lib/inspection.sh
source scripts/lib/navigation-task.sh
caller=$PWD
target=mock
docker() {
    [[ $1 == exec && $2 == mock && $6 == inspection_manager.cli ]] || return 1
    shift 6
    printf '%s\\0' "$@" > "$NAV_RESULTS_ROOT/args"
    echo '{"accepted":"1234567890abcdef1234567890abcdef"}'
}
submit_task "$@"
"""
        result = subprocess.run(["bash", "-c", script, "mock", *args],
                                cwd=ROOT, text=True, capture_output=True,
                                env=dict(os.environ, NAV_RESULTS_ROOT=str(self.root),
                                         INSPECTION_PROJECT_ROOT=str(ROOT),
                                         DISPLAY="", WAYLAND_DISPLAY="", XDG_RUNTIME_DIR=""))
        sent = self.root / "args"
        if not valid:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(sent.exists())
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(str(self.root / "site-a" / "navigation"), result.stdout)
        return parse_request(sent.read_text().split("\0")[:-1])

    def test_map_points_and_circle_match_across_wrapper_and_cli(self):
        self.assertEqual(self.submit("patrol", "--run", "site-a", "--points", "point3",
                                     "point1", "--map", str(self.maps), "--circle", "0"),
                         dict(action="patrol", run="site-a", points=["point3", "point1"], cycles=0))

    def test_plan_flag_never_becomes_a_patrol(self):
        self.assertEqual(self.submit("patrol", "--map", str(self.maps.parents[1]),
                                     "--plan-only", "--point", "point2"),
                         dict(action="plan-only", run="site-a", point="point2"))

    def test_different_map_or_invalid_cycles_are_not_submitted(self):
        for args in (["--map", str(self.root / "site-b")], ["--map", "/tmp"],
                     ["--circle", "-1"], ["--circle", "0", "--cycles", "1"]):
            with self.subTest(args=args):
                self.submit("patrol", "--run", "site-a", *args, valid=False)
