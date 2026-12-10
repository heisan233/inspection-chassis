import importlib.util
import pathlib
import struct
import tempfile
import unittest

import numpy as np


SCRIPT_PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "pointcloud_to_nav2_map.py"


def load_module():
    spec = importlib.util.spec_from_file_location("pointcloud_to_nav2_map", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class PointcloudToNav2MapTest(unittest.TestCase):
    def test_load_binary_pcd_xyz(self):
        module = load_module()

        with tempfile.TemporaryDirectory() as tmpdir:
            pcd_path = pathlib.Path(tmpdir) / "sample.pcd"
            header = "\n".join([
                "# .PCD v0.7 - Point Cloud Data file format",
                "VERSION 0.7",
                "FIELDS x y z intensity",
                "SIZE 4 4 4 4",
                "TYPE F F F F",
                "COUNT 1 1 1 1",
                "WIDTH 2",
                "HEIGHT 1",
                "VIEWPOINT 0 0 0 1 0 0 0",
                "POINTS 2",
                "DATA binary",
                "",
            ]).encode("ascii")
            points = struct.pack("ffffffff", 1.0, 2.0, 0.2, 10.0, 3.0, 4.0, 0.4, 20.0)
            pcd_path.write_bytes(header + points)

            xyz = module.load_point_cloud_xyz(pcd_path)

            np.testing.assert_allclose(xyz, np.array([[1.0, 2.0, 0.2], [3.0, 4.0, 0.4]], dtype=np.float32))

    def test_build_and_write_nav2_map(self):
        module = load_module()

        with tempfile.TemporaryDirectory() as tmpdir:
            points = np.array([
                [0.0, 0.0, 0.1],
                [1.0, 0.0, 0.1],
                [1.0, 1.0, 0.1],
            ], dtype=np.float32)

            occupancy, metadata = module.build_occupancy_image(
                points,
                resolution=0.5,
                z_min=0.0,
                z_max=0.3,
                padding=1.0,
                occupied_radius=0,
            )

            self.assertEqual(occupancy.ndim, 2)
            self.assertGreaterEqual(int((occupancy == 0).sum()), 3)

            out_prefix = pathlib.Path(tmpdir) / "nav2_map"
            module.write_nav2_map(out_prefix, occupancy, metadata)

            self.assertTrue((pathlib.Path(tmpdir) / "nav2_map.pgm").exists())
            yaml_path = pathlib.Path(tmpdir) / "nav2_map.yaml"
            self.assertTrue(yaml_path.exists())
            yaml_text = yaml_path.read_text(encoding="utf-8")
            self.assertIn("image: nav2_map.pgm", yaml_text)
            self.assertIn("resolution: 0.5", yaml_text)


if __name__ == "__main__":
    unittest.main()
