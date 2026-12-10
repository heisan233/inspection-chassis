import unittest

from inspection_vision.postprocess import (
    ClassSpec,
    Detection,
    assemble_character_values,
    filter_detections,
    row_major_sort,
)


class PostprocessTests(unittest.TestCase):
    def test_filters_detections_by_per_class_score(self):
        specs = [
            ClassSpec(code="digit_frame", score=0.6),
            ClassSpec(code="other", score=0.8),
        ]
        detections = [
            Detection([0, 0, 10, 10], 0.59, 0),
            Detection([1, 1, 11, 11], 0.6, 0),
            Detection([2, 2, 12, 12], 0.79, 1),
            Detection([3, 3, 13, 13], 0.81, 1),
            Detection([4, 4, 14, 14], 0.99, 99),
        ]

        filtered = filter_detections(detections, specs)

        self.assertEqual([d.bbox for d in filtered], [[1, 1, 11, 11], [3, 3, 13, 13]])
        self.assertEqual([d.code for d in filtered], ["digit_frame", "other"])

    def test_row_major_sort_orders_top_to_bottom_then_left_to_right(self):
        detections = [
            Detection([40, 42, 50, 52], 0.9, 0, "b2"),
            Detection([30, 10, 40, 20], 0.9, 0, "a2"),
            Detection([10, 40, 20, 50], 0.9, 0, "b1"),
            Detection([10, 12, 20, 22], 0.9, 0, "a1"),
        ]

        sorted_detections = row_major_sort(detections)

        self.assertEqual([d.code for d in sorted_detections], ["a1", "a2", "b1", "b2"])

    def test_assembles_one_value_per_row_even_with_large_horizontal_gaps(self):
        chars = [
            Detection([30, 10, 40, 20], 0.9, 3, "1"),
            Detection([42, 10, 52, 20], 0.9, 4, "2"),
            Detection([64, 10, 74, 20], 0.9, 1, "dot"),
            Detection([76, 10, 86, 20], 0.9, 5, "3"),
            Detection([10, 40, 20, 50], 0.9, 0, "minus"),
            Detection([22, 40, 32, 50], 0.9, 6, "4"),
            Detection([80, 40, 90, 50], 0.9, 7, "5"),
            Detection([92, 40, 102, 50], 0.9, 8, "6"),
        ]

        values = assemble_character_values(chars)

        self.assertEqual([v.text for v in values], ["12.3", "-456"])
        self.assertEqual([v.bbox for v in values], [[30, 10, 86, 20], [10, 40, 102, 50]])

    def test_assembles_negative_value_when_minus_has_large_gap_before_digit(self):
        chars = [
            Detection([10, 10, 18, 30], 0.9, 0, "minus"),
            Detection([55, 10, 70, 30], 0.9, 9, "7"),
        ]

        values = assemble_character_values(chars)

        self.assertEqual([v.text for v in values], ["-7"])
        self.assertEqual(values[0].bbox, [10, 10, 70, 30])

    def test_assembles_decimal_point_from_digit_lower_right_into_same_row(self):
        chars = [
            Detection([10, 10, 22, 30], 0.9, 3, "1"),
            Detection([24, 10, 36, 30], 0.9, 4, "2"),
            Detection([38, 38, 42, 42], 0.9, 1, "dot"),
            Detection([44, 10, 56, 30], 0.9, 5, "3"),
        ]

        values = assemble_character_values(chars)

        self.assertEqual([v.text for v in values], ["12.3"])
        self.assertEqual(values[0].bbox, [10, 10, 56, 42])

    def test_deduplicates_adjacent_minus_and_decimal_points(self):
        chars = [
            Detection([10, 10, 18, 30], 0.9, 0, "minus"),
            Detection([19, 10, 27, 30], 0.8, 0, "minus"),
            Detection([40, 10, 52, 30], 0.9, 3, "1"),
            Detection([54, 36, 58, 40], 0.9, 1, "dot"),
            Detection([59, 36, 63, 40], 0.7, 1, "dot"),
            Detection([66, 10, 78, 30], 0.9, 4, "2"),
        ]

        values = assemble_character_values(chars)

        self.assertEqual([v.text for v in values], ["-1.2"])

    def test_removes_straddling_box_between_two_digits(self):
        # 粘连框与左右数字均有显著x方向重叠，应被删除
        chars = [
            Detection([10, 10, 20, 30], 0.9, 3, "1"),
            Detection([14, 10, 32, 30], 0.7, 4, "2"),  # straddling, overlaps both 1 and 3
            Detection([24, 10, 34, 30], 0.9, 5, "3"),
        ]

        values = assemble_character_values(chars)

        self.assertEqual([v.text for v in values], ["13"])

    def test_keeps_straddling_box_when_only_one_neighbor_overlaps(self):
        # 只与一侧邻居重叠，不判定为粘连框
        chars = [
            Detection([10, 10, 22, 30], 0.9, 3, "1"),
            Detection([18, 10, 30, 30], 0.7, 4, "2"),  # overlaps left only
            Detection([42, 10, 54, 30], 0.9, 5, "3"),
        ]

        values = assemble_character_values(chars)

        self.assertEqual([v.text for v in values], ["123"])

    def test_removes_straddling_with_remove_straddling_false(self):
        chars = [
            Detection([10, 10, 20, 30], 0.9, 3, "1"),
            Detection([14, 10, 32, 30], 0.7, 4, "2"),
            Detection([24, 10, 34, 30], 0.9, 5, "3"),
        ]

        values = assemble_character_values(chars, remove_straddling=False)

        self.assertEqual([v.text for v in values], ["123"])


if __name__ == "__main__":
    unittest.main()
