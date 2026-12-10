import unittest
from unittest.mock import MagicMock

from inspection_robot.pelco_d import PelcoDController


class PelcoDControllerTests(unittest.TestCase):
    def test_set_position_sets_x_y_and_z_in_order(self):
        controller = PelcoDController.__new__(PelcoDController)
        calls = []
        controller.set_x_angle = MagicMock(side_effect=lambda angle: calls.append(("x", angle)))
        controller.set_y_angle = MagicMock(side_effect=lambda angle: calls.append(("y", angle)))
        controller.set_z_zoom = MagicMock(side_effect=lambda zoom: calls.append(("z", zoom)))

        controller.set_position(90.0, 10.0, 5.5)

        self.assertEqual(calls, [("x", 90.0), ("y", 10.0), ("z", 5.5)])

    def test_query_position_returns_x_y_and_z_values(self):
        controller = PelcoDController.__new__(PelcoDController)
        controller.query_x_angle = MagicMock(return_value=90.0)
        controller.query_y_angle = MagicMock(return_value=10.0)
        controller.query_z_zoom = MagicMock(return_value=5.5)

        position = controller.query_position()

        self.assertEqual(position, (90.0, 10.0, 5.5))


if __name__ == "__main__":
    unittest.main()
