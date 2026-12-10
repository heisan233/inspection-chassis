import tempfile
import unittest
from pathlib import Path

from utils import image_bytes_to_base64, save_bytes_to_path


class UtilsTests(unittest.TestCase):
    def test_image_bytes_to_base64_returns_encoded_string(self):
        result = image_bytes_to_base64(b"test-image")

        self.assertEqual(result, "dGVzdC1pbWFnZQ==")

    def test_save_bytes_to_path_writes_bytes_to_target_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target_path = Path(temp_dir) / "snapshot.jpg"

            saved_path = save_bytes_to_path(b"raw-image-bytes", target_path)

            self.assertEqual(saved_path, target_path)
            self.assertTrue(target_path.exists())
            self.assertEqual(target_path.read_bytes(), b"raw-image-bytes")

    def test_save_bytes_to_path_appends_suffix_from_content_type_when_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target_path = Path(temp_dir) / "snapshot"

            saved_path = save_bytes_to_path(
                b"raw-image-bytes",
                target_path,
                content_type="image/jpeg",
            )

            self.assertEqual(saved_path, target_path.with_suffix(".jpg"))
            self.assertTrue(saved_path.exists())
            self.assertEqual(saved_path.read_bytes(), b"raw-image-bytes")

    def test_save_bytes_to_path_appends_suffix_from_file_signature_when_content_type_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target_path = Path(temp_dir) / "snapshot"

            saved_path = save_bytes_to_path(
                b"\x89PNG\r\n\x1a\nrest-of-png",
                target_path,
            )

            self.assertEqual(saved_path, target_path.with_suffix(".png"))
            self.assertTrue(saved_path.exists())


if __name__ == "__main__":
    unittest.main()
