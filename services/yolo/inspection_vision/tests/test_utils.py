import unittest

import numpy as np

from inspection_vision.utils import _screen_label_items, draw_meter_readings


class UtilsTests(unittest.TestCase):
    def test_draws_meter_screen_boxes_and_screen_value_label(self):
        image = np.full((80, 80, 3), 255, dtype=np.uint8)
        result = {
            "values": {
                "1-1-1": "12.3",
                "1-1-2": "-4",
            },
            "meters": [
                {
                    "bbox": [10, 10, 70, 70],
                    "screens": [
                        {
                            "bbox": [20, 25, 60, 55],
                            "values": [
                                {"key": "1-1-1", "text": "12.3"},
                                {"key": "1-1-2", "text": "-4"},
                            ],
                        }
                    ],
                }
            ]
        }

        annotated = draw_meter_readings(image, result)

        self.assertIsNot(annotated, image)
        self.assertTrue(np.array_equal(image[10, 10], [255, 255, 255]))
        self.assertTrue(np.array_equal(annotated[10, 10], [0, 0, 255]))
        self.assertTrue(np.array_equal(annotated[25, 20], [0, 128, 0]))
        label_pixels = [
            annotated[y, x]
            for x in range(20, 60)
            for y in range(12, 25)
        ]
        self.assertTrue(any(not np.array_equal(pixel, [255, 255, 255]) for pixel in label_pixels))

    def test_label_uses_deduplicated_top_level_values_and_keeps_raw_nested_values(self):
        screen = {
            "values": [
                {"key": "1-1-1", "text": "--1..2"},
            ],
        }
        result = {
            "values": {
                "1-1-1": "-1.2",
            }
        }

        self.assertEqual(_screen_label_items(screen, result), [("1-1-1", "-1.2")])

    def test_draws_key_and_value_with_different_colors(self):
        image = np.full((80, 130, 3), 255, dtype=np.uint8)
        result = {
            "values": {
                "1-1-1": "-1.2",
            },
            "meters": [
                {
                    "bbox": [10, 10, 120, 70],
                    "screens": [
                        {
                            "bbox": [20, 25, 110, 55],
                            "values": [{"key": "1-1-1", "text": "--1..2"}],
                        }
                    ],
                }
            ],
        }

        annotated = draw_meter_readings(
            image,
            result,
            key_color=(0, 128, 255),
            text_color=(255, 0, 0),
        )

        label_pixels = [
            annotated[y, x]
            for x in range(20, 110)
            for y in range(12, 25)
        ]
        self.assertTrue(any(pixel[2] > pixel[0] for pixel in label_pixels))
        self.assertTrue(any(pixel[0] > pixel[2] for pixel in label_pixels))


if __name__ == "__main__":
    unittest.main()
