import base64
import unittest

import cv2
import numpy as np

from inspection_vision.protocol import (
    decode_base64_image,
    result_to_response_data,
    text_to_float,
)


class ProtocolTests(unittest.TestCase):
    def test_decodes_base64_image(self):
        source = np.full((4, 5, 3), 127, dtype=np.uint8)
        ok, encoded = cv2.imencode(".png", source)
        self.assertTrue(ok)

        image = decode_base64_image(base64.b64encode(encoded).decode("ascii"))

        self.assertEqual(image.shape, (4, 5, 3))

    def test_rejects_invalid_base64(self):
        with self.assertRaisesRegex(ValueError, "valid Base64"):
            decode_base64_image("not base64!")

    def test_converts_pipeline_result_to_meter_response_data(self):
        result = {
            "values": {"1-1-1": "28.5", "1-1-2": "2."},
            "meters": [
                {
                    "screens": [
                        {
                            "values": [
                                {"key": "1-1-1", "bbox": [1, 2, 3, 4]},
                                {"key": "1-1-2", "bbox": [5, 6, 7, 8]},
                            ]
                        }
                    ]
                }
            ],
        }

        self.assertEqual(
            result_to_response_data(result),
            [
                {"position": "1-1-1", "value": 28.5, "bbox": [1, 2, 3, 4]},
                {"position": "1-1-2", "value": 2.0, "bbox": [5, 6, 7, 8]},
            ],
        )

    def test_invalid_text_becomes_none(self):
        self.assertIsNone(text_to_float("--"))
        self.assertIsNone(text_to_float("."))


if __name__ == "__main__":
    unittest.main()

