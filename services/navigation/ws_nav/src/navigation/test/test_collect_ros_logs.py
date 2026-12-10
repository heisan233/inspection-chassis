import pathlib
import subprocess
import tempfile
import unittest


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'collect_ros_logs.py'


class CollectRosLogsTest(unittest.TestCase):
    def test_generates_combined_and_alert_logs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_dir = pathlib.Path(tmpdir) / 'run'
            log_dir.mkdir()
            (log_dir / 'node_a.log').write_text(
                '\n'.join([
                    '[INFO] [1.000000000] [node_a]: start',
                    '[WARN] [2.000000000] [node_a]: degraded',
                ]),
                encoding='utf-8',
            )
            (log_dir / 'node_b.log').write_text(
                '\n'.join([
                    '[ERROR] [1.500000000] [node_b]: failed',
                    'unparsed trailing line',
                ]),
                encoding='utf-8',
            )

            result = subprocess.run(
                ['python3', str(SCRIPT), '--log-dir', str(log_dir)],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, msg=result.stderr)
            combined = (log_dir / 'combined.log').read_text(encoding='utf-8')
            alerts = (log_dir / 'alerts.log').read_text(encoding='utf-8')

            self.assertIn('[1970-01-01 08:00:01.000] [1.000000000] [node_a] [INFO] start', combined)
            self.assertIn('[1970-01-01 08:00:01.500] [1.500000000] [node_b] [ERROR] failed', combined)
            self.assertIn('[unparsed] unparsed trailing line', combined)
            self.assertIn('## node_a.log', alerts)
            self.assertIn('[WARN] [2.000000000] [node_a]: degraded', alerts)
            self.assertIn('## node_b.log', alerts)
            self.assertIn('[ERROR] [1.500000000] [node_b]: failed', alerts)

    def test_defaults_to_latest_run_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base_dir = pathlib.Path(tmpdir) / 'ws_nav_logs'
            run_dir = base_dir / '2026-04-22-12-00-00-navigation'
            run_dir.mkdir(parents=True)
            latest = base_dir / 'latest'
            latest.symlink_to(run_dir.name)
            (run_dir / 'node_a.log').write_text('[INFO] [1.000000000] [node_a]: start\n', encoding='utf-8')

            result = subprocess.run(
                ['python3', str(SCRIPT), '--base-dir', str(base_dir)],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, msg=result.stderr)
            self.assertTrue((run_dir / 'combined.log').exists())
            self.assertTrue((run_dir / 'alerts.log').exists())
