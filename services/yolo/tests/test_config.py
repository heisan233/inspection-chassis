import json
import tempfile
import unittest
from pathlib import Path

from inspection_vision.config import load_classes, load_pipeline_config


class ConfigTests(unittest.TestCase):
    def test_loads_classes_from_json_array(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "classes.json"
            path.write_text(json.dumps([{"code": "0", "score": 0.3}]), encoding="utf-8")

            specs = load_classes(path)

        self.assertEqual(specs[0].code, "0")
        self.assertEqual(specs[0].score, 0.3)

    def test_loads_pipeline_config_yaml_subset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config_path = root / "app.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "models:",
                        "  frame: models/frame.pt",
                        "  screen: models/screen.pt",
                        "  chars: models/chars.pt",
                        "classes:",
                        "  frame: config/classes_1.json",
                        "  screen: config/classes_2.json",
                        "  chars: config/classes_3.json",
                        "runtime:",
                        "  device: cuda:0",
                        "output:",
                        "  save_raw_image: true",
                        "  save_detected_image: false",
                        "  save_detected_data: true",
                        "  raw_image_dir: outputs/raw",
                        "  detected_image_dir: outputs/detected",
                        "  detected_data_dir: outputs/data",
                    ]
                ),
                encoding="utf-8",
            )

            config = load_pipeline_config(config_path)

        self.assertEqual(config.model_paths["frame"], root / "models/frame.pt")
        self.assertEqual(config.class_paths["chars"], root / "config/classes_3.json")
        self.assertEqual(config.device, "cuda:0")
        self.assertTrue(config.save_raw_image)
        self.assertFalse(config.save_detected_image)
        self.assertTrue(config.save_detected_data)
        self.assertEqual(config.raw_image_dir, root / "outputs/raw")
        self.assertEqual(config.detected_image_dir, root / "outputs/detected")
        self.assertEqual(config.detected_data_dir, root / "outputs/data")

    def test_default_config_resolves_paths_from_config_file_directory(self):
        config = load_pipeline_config("config/app.yaml")

        self.assertEqual(config.model_paths["frame"], Path("config/../resource/m1.pt"))
        self.assertEqual(config.class_paths["frame"], Path("config/classes_1.json"))
        self.assertFalse(config.save_raw_image)
        self.assertTrue(config.save_detected_image)
        self.assertTrue(config.save_detected_data)
        self.assertEqual(config.raw_image_dir, Path("config/../result/raw"))
        self.assertEqual(config.detected_image_dir, Path("config/../result/detected"))
        self.assertEqual(config.detected_data_dir, Path("config/../result/data"))

    def test_output_config_defaults_when_section_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config_path = root / "app.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "models:",
                        "  frame: models/frame.pt",
                        "  screen: models/screen.pt",
                        "  chars: models/chars.pt",
                        "classes:",
                        "  frame: config/classes_1.json",
                        "  screen: config/classes_2.json",
                        "  chars: config/classes_3.json",
                    ]
                ),
                encoding="utf-8",
            )

            config = load_pipeline_config(config_path)

        self.assertFalse(config.save_raw_image)
        self.assertFalse(config.save_detected_image)
        self.assertFalse(config.save_detected_data)
        self.assertEqual(config.raw_image_dir, root / "../result/raw")
        self.assertEqual(config.detected_image_dir, root / "../result/detected")
        self.assertEqual(config.detected_data_dir, root / "../result/data")



if __name__ == "__main__":
    unittest.main()
