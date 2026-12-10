import pathlib
import unittest
import xml.etree.ElementTree as ET


PACKAGE_XML = pathlib.Path(__file__).resolve().parents[1] / 'package.xml'
CMAKE_LISTS = pathlib.Path(__file__).resolve().parents[1] / 'CMakeLists.txt'


class NavigationPackageDependenciesTest(unittest.TestCase):
    def test_declares_nav2_plugin_runtime_dependencies_used_by_params(self):
        root = ET.parse(PACKAGE_XML).getroot()
        exec_depends = {
            element.text.strip()
            for element in root.findall('exec_depend')
            if element.text and element.text.strip()
        }

        self.assertIn('nav2_navfn_planner', exec_depends)
        self.assertIn('nav2_dwb_controller', exec_depends)
        self.assertIn('nav2_rotation_shim_controller', exec_depends)
        self.assertIn('nav2_regulated_pure_pursuit_controller', exec_depends)
        self.assertIn('nav2_velocity_smoother', exec_depends)

    def test_declares_time_sync_diagnostic_runtime_dependencies_and_install(self):
        root = ET.parse(PACKAGE_XML).getroot()
        exec_depends = {
            element.text.strip()
            for element in root.findall('exec_depend')
            if element.text and element.text.strip()
        }
        cmake_text = CMAKE_LISTS.read_text(encoding='utf-8')

        self.assertIn('rclpy', exec_depends)
        self.assertIn('sensor_msgs', exec_depends)
        self.assertIn('nav_msgs', exec_depends)
        self.assertIn('tf2_ros', exec_depends)
        self.assertIn('scripts/diagnose_time_sync.py', cmake_text)

    def test_declares_target_delta_monitor_runtime_dependencies_and_install(self):
        root = ET.parse(PACKAGE_XML).getroot()
        exec_depends = {
            element.text.strip()
            for element in root.findall('exec_depend')
            if element.text and element.text.strip()
        }
        cmake_text = CMAKE_LISTS.read_text(encoding='utf-8')

        self.assertIn('rclpy', exec_depends)
        self.assertIn('python3-yaml', exec_depends)
        self.assertIn('action_msgs', exec_depends)
        self.assertIn('geometry_msgs', exec_depends)
        self.assertIn('tf2_ros', exec_depends)
        self.assertIn('scripts/target_pose_delta_monitor.py', cmake_text)

    def test_log_collection_script_is_installed_as_ros2_executable(self):
        script = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'collect_ros_logs.py'
        cmake_text = CMAKE_LISTS.read_text(encoding='utf-8')

        self.assertIn('scripts/collect_ros_logs.py', cmake_text)
        self.assertTrue(script.stat().st_mode & 0o111, f'{script} must be executable for ros2 run')


if __name__ == '__main__':
    unittest.main()
