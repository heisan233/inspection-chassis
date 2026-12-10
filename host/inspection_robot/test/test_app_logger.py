import unittest
from pathlib import Path

import app_logger


class AppLoggerTests(unittest.TestCase):
    def test_logs_are_written_under_project_log_directory(self):
        message = "app_logger_file_output_test"

        app_logger.logger.info(message)

        self.assertEqual(app_logger.LOG_DIR, Path("/home/liyihan/work/inspection_robot/log"))
        self.assertTrue(app_logger.LOG_DIR.exists())
        self.assertEqual(app_logger.LOG_FILE_PATH.parent, app_logger.LOG_DIR)
        self.assertTrue(app_logger.LOG_FILE_PATH.exists())


if __name__ == "__main__":
    unittest.main()
