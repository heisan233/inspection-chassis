import pathlib
import unittest

try:
    import yaml
except ModuleNotFoundError:
    yaml = None


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
NAVIGATION_DIR = REPO_ROOT / 'navigation'
HEADER_FILE = NAVIGATION_DIR / 'include' / 'navigation' / 'final_pose_controller.hpp'
SOURCE_FILE = NAVIGATION_DIR / 'src' / 'final_pose_controller.cpp'
PLUGIN_FILE = NAVIGATION_DIR / 'final_pose_controller_plugin.xml'
RPP_CONFIG = NAVIGATION_DIR / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params.yaml'


class FinalPoseControllerContractTest(unittest.TestCase):
    def load_yaml(self, config_file):
        if yaml is None:
            self.skipTest('PyYAML is not installed in this environment')
        return yaml.safe_load(config_file.read_text(encoding='utf-8'))

    def test_plugin_files_define_final_pose_controller(self):
        self.assertTrue(HEADER_FILE.exists(), f'{HEADER_FILE} should exist')
        self.assertTrue(SOURCE_FILE.exists(), f'{SOURCE_FILE} should exist')
        self.assertTrue(PLUGIN_FILE.exists(), f'{PLUGIN_FILE} should exist')

        plugin_text = PLUGIN_FILE.read_text(encoding='utf-8')
        self.assertIn('navigation::FinalPoseController', plugin_text)
        self.assertIn('nav2_core::Controller', plugin_text)

    def test_final_pose_controller_uses_delta_names_not_error_names(self):
        source_text = SOURCE_FILE.read_text(encoding='utf-8')

        for expected_name in ('forward_delta', 'lateral_delta', 'xy_delta', 'yaw_delta'):
            self.assertIn(expected_name, source_text)

        self.assertNotIn('forward_error', source_text)
        self.assertNotIn('lateral_error', source_text)
        self.assertNotIn('xy_error', source_text)
        self.assertNotIn('yaw_error', source_text)

    def test_final_pose_controller_xy_phase_keeps_forward_motion(self):
        source_text = SOURCE_FILE.read_text(encoding='utf-8')

        self.assertIn('computeFinalPoseCommand', source_text)
        self.assertIn('xy_delta > xy_goal_tolerance_', source_text)
        self.assertIn('min_linear_vel_', source_text)
        self.assertIn('max_angular_vel_xy_', source_text)

    def test_final_pose_controller_blends_yaw_during_close_xy_phase(self):
        source_text = SOURCE_FILE.read_text(encoding='utf-8')

        self.assertIn('xy_yaw_blend_window_', source_text)
        self.assertIn('k_yaw_during_xy_', source_text)
        self.assertIn('yaw_blend_weight', source_text)
        self.assertIn('k_yaw_during_xy_ * yaw_delta', source_text)
        self.assertIn('(1.0 - yaw_blend_weight) * k_heading_ * motion_heading_delta', source_text)
        self.assertLess(
            source_text.index('k_yaw_during_xy_ * yaw_delta'),
            source_text.index('cmd.twist.angular.z = std::clamp('),
        )

    def test_final_pose_controller_uses_hysteresis_between_xy_and_yaw_phases(self):
        header_text = HEADER_FILE.read_text(encoding='utf-8')
        source_text = SOURCE_FILE.read_text(encoding='utf-8')

        self.assertIn('xy_yaw_switch_margin_', header_text)
        self.assertIn('final_xy_mode_', header_text)
        self.assertIn('plugin_name_ + ".xy_yaw_switch_margin"', source_text)
        self.assertIn('xy_delta > xy_goal_tolerance_ + xy_yaw_switch_margin_', source_text)
        self.assertIn('xy_delta <= xy_goal_tolerance_', source_text)
        self.assertIn('final_xy_mode_ = true;', source_text)
        self.assertLess(
            source_text.index('xy_delta > xy_goal_tolerance_ + xy_yaw_switch_margin_'),
            source_text.index('if (final_xy_mode_)'),
        )

    def test_final_pose_controller_aligns_to_lateral_target_before_driving(self):
        header_text = HEADER_FILE.read_text(encoding='utf-8')
        source_text = SOURCE_FILE.read_text(encoding='utf-8')

        self.assertIn('lateral_alignment_forward_threshold_', header_text)
        self.assertIn('lateral_alignment_min_heading_', header_text)
        self.assertIn('plugin_name_ + ".lateral_alignment_forward_threshold"', source_text)
        self.assertIn('plugin_name_ + ".lateral_alignment_min_heading"', source_text)
        self.assertIn('const bool align_lateral_target', source_text)
        self.assertIn('std::abs(forward_delta) < lateral_alignment_forward_threshold_', source_text)
        self.assertIn('std::abs(lateral_delta) > xy_goal_tolerance_', source_text)
        self.assertIn('std::abs(motion_heading_delta) > lateral_alignment_min_heading_', source_text)
        self.assertIn('if (align_lateral_target) {', source_text)
        self.assertIn('cmd.twist.angular.z = limitedAbs(', source_text)
        self.assertLess(
            source_text.index('if (align_lateral_target) {'),
            source_text.index('cmd.twist.linear.x = limitedAbs('),
        )

    def test_final_pose_controller_can_reverse_only_in_final_xy_phase(self):
        source_text = SOURCE_FILE.read_text(encoding='utf-8')

        self.assertIn('allow_final_reversing_', source_text)
        self.assertIn('reverse_heading_delta', source_text)
        self.assertIn('allow_final_reversing_ && forward_delta < 0.0', source_text)
        self.assertIn('std::atan2(-lateral_delta, -forward_delta)', source_text)

    def test_final_pose_controller_transforms_goal_with_latest_available_tf(self):
        source_text = SOURCE_FILE.read_text(encoding='utf-8')

        self.assertIn('goal.header.stamp.sec = 0;', source_text)
        self.assertIn('goal.header.stamp.nanosec = 0;', source_text)
        self.assertLess(
            source_text.index('goal.header.stamp.sec = 0;'),
            source_text.index('tf_->transform(goal, pose.header.frame_id)'),
        )
        self.assertLess(
            source_text.index('goal.header.stamp.nanosec = 0;'),
            source_text.index('tf_->transform(goal, pose.header.frame_id)'),
        )
        self.assertNotIn('goal.header.stamp = pose.header.stamp;', source_text)

    def test_mid360s_rpp_config_uses_final_pose_controller_wrapping_rpp(self):
        data = self.load_yaml(RPP_CONFIG)
        controller_params = data['controller_server']['ros__parameters']
        follow_path = controller_params['FollowPath']

        self.assertEqual('navigation::FinalPoseController', follow_path['plugin'])
        self.assertEqual(
            'nav2_regulated_pure_pursuit_controller::RegulatedPurePursuitController',
            follow_path['primary_controller'],
        )
        self.assertEqual(0.5, follow_path['final_window'])
        self.assertEqual(0.05, follow_path['xy_goal_tolerance'])
        self.assertEqual(0.05, follow_path['yaw_goal_tolerance'])
        self.assertEqual(0.08, follow_path['xy_yaw_blend_window'])
        self.assertEqual(0.3, follow_path['k_yaw_during_xy'])
        self.assertEqual(0.02, follow_path['xy_yaw_switch_margin'])
        self.assertEqual(0.03, follow_path['lateral_alignment_forward_threshold'])
        self.assertEqual(0.6, follow_path['lateral_alignment_min_heading'])
        self.assertTrue(follow_path['allow_final_reversing'])
        self.assertFalse(follow_path['allow_reversing'])

        self.assertEqual('nav2_controller::PoseProgressChecker', controller_params['progress_checker']['plugin'])
        self.assertEqual(0.02, controller_params['progress_checker']['required_movement_radius'])
        self.assertEqual(0.02, controller_params['progress_checker']['required_movement_angle'])
        self.assertEqual(30.0, controller_params['progress_checker']['movement_time_allowance'])


if __name__ == '__main__':
    unittest.main()
