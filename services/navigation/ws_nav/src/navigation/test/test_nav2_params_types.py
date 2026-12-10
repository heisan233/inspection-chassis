import pathlib
import unittest
import xml.etree.ElementTree as ET

try:
    import yaml
except ModuleNotFoundError:
    yaml = None


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG_FILES = [
    REPO_ROOT / 'navigation' / 'config' / 'robots' / 'default' / 'nav2_params.yaml',
    REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params.yaml',
    REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params_navfn_dwb.yaml',
]


class Nav2ParamsTypesTest(unittest.TestCase):
    def load_yaml(self, config_file):
        if yaml is None:
            self.skipTest('PyYAML is not installed in this environment')
        return yaml.safe_load(config_file.read_text(encoding='utf-8'))

    def test_costmap_width_and_height_are_integers(self):
        for config_file in CONFIG_FILES:
            data = self.load_yaml(config_file)
            for costmap_name in ('global_costmap', 'local_costmap'):
                params = data[costmap_name][costmap_name]['ros__parameters']
                self.assertIsInstance(params['width'], int, f'{config_file} {costmap_name}.width')
                self.assertIsInstance(params['height'], int, f'{config_file} {costmap_name}.height')

    def test_bt_plugin_list_excludes_missing_humble_library(self):
        for config_file in CONFIG_FILES:
            data = self.load_yaml(config_file)
            plugins = data['bt_navigator']['ros__parameters']['plugin_lib_names']
            self.assertNotIn('nav2_path_expiring_timer_condition_bt_node', plugins)

    def test_bt_navigator_uses_explicit_bt_loop_duration_instead_of_implicit_default(self):
        for config_file in CONFIG_FILES:
            data = self.load_yaml(config_file)
            bt_params = data['bt_navigator']['ros__parameters']
            self.assertIn('bt_loop_duration', bt_params, f'{config_file} bt_navigator.bt_loop_duration')
            self.assertEqual(100, bt_params['bt_loop_duration'], f'{config_file} bt_navigator.bt_loop_duration')

    def test_transform_tolerance_is_not_too_small_for_localization_latency(self):
        for config_file in CONFIG_FILES:
            data = self.load_yaml(config_file)
            behavior_params = data['behavior_server']['ros__parameters']
            controller_params = data['controller_server']['ros__parameters']
            global_costmap_params = data['global_costmap']['global_costmap']['ros__parameters']
            local_costmap_params = data['local_costmap']['local_costmap']['ros__parameters']

            self.assertGreaterEqual(behavior_params['transform_tolerance'], 0.5, f'{config_file} behavior_server.transform_tolerance')
            self.assertGreaterEqual(controller_params['FollowPath']['transform_tolerance'], 0.5, f'{config_file} controller_server.FollowPath.transform_tolerance')
            self.assertGreaterEqual(global_costmap_params['transform_tolerance'], 0.5, f'{config_file} global_costmap.transform_tolerance')
            self.assertGreaterEqual(local_costmap_params['transform_tolerance'], 0.5, f'{config_file} local_costmap.transform_tolerance')

    def test_mid360s_progress_checker_and_local_inflation_are_tuned_for_slow_start_motion(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params_navfn_dwb.yaml'
        data = self.load_yaml(config_file)
        controller_params = data['controller_server']['ros__parameters']
        local_costmap_params = data['local_costmap']['local_costmap']['ros__parameters']
        local_cloud = local_costmap_params['voxel_layer']['pointcloud']

        self.assertEqual(0.1, controller_params['progress_checker']['required_movement_radius'])
        self.assertEqual(15.0, controller_params['progress_checker']['movement_time_allowance'])
        self.assertEqual(0.4, local_costmap_params['inflation_layer']['inflation_radius'])
        self.assertEqual(8.0, local_cloud['raytrace_max_range'])
        self.assertEqual(6.0, local_cloud['obstacle_max_range'])
        self.assertEqual(0.015, controller_params['FollowPath']['BaseObstacle.scale'])

    def test_mid360s_costmaps_tolerate_measured_fastlio_tf_latency(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params_navfn_dwb.yaml'
        data = self.load_yaml(config_file)
        global_costmap_params = data['global_costmap']['global_costmap']['ros__parameters']
        local_costmap_params = data['local_costmap']['local_costmap']['ros__parameters']

        self.assertGreaterEqual(global_costmap_params['transform_tolerance'], 2.5)
        self.assertGreaterEqual(local_costmap_params['transform_tolerance'], 2.0)
        self.assertGreaterEqual(global_costmap_params['voxel_layer']['pointcloud']['tf_filter_tolerance'], 2.0)
        self.assertGreaterEqual(local_costmap_params['voxel_layer']['pointcloud']['tf_filter_tolerance'], 2.0)

    def test_mid360s_observations_persist_long_enough_to_reduce_costmap_flicker(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params_navfn_dwb.yaml'
        data = self.load_yaml(config_file)
        global_cloud = data['global_costmap']['global_costmap']['ros__parameters']['voxel_layer']['pointcloud']
        local_cloud = data['local_costmap']['local_costmap']['ros__parameters']['voxel_layer']['pointcloud']

        self.assertGreaterEqual(global_cloud['observation_persistence'], 0.3)
        self.assertGreaterEqual(local_cloud['observation_persistence'], 0.3)

    def test_mid360s_rpp_voxel_grid_keeps_sensor_origin_inside_bounds(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params.yaml'
        data = self.load_yaml(config_file)

        for costmap_name in ('global_costmap', 'local_costmap'):
            voxel_layer = data[costmap_name][costmap_name]['ros__parameters']['voxel_layer']
            self.assertLessEqual(
                voxel_layer['origin_z'],
                -0.8,
                f'{costmap_name} voxel origin_z must leave margin below observed sensor origin',
            )
            self.assertGreaterEqual(
                voxel_layer['origin_z'] + voxel_layer['z_resolution'] * voxel_layer['z_voxels'],
                1.5,
                f'{costmap_name} voxel grid must retain enough height after lowering origin_z',
            )

    def test_mid360s_local_costmap_uses_voxel_layer_without_scan_obstacle_layer(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params_navfn_dwb.yaml'
        data = self.load_yaml(config_file)
        local_costmap_params = data['local_costmap']['local_costmap']['ros__parameters']
        voxel_layer = local_costmap_params['voxel_layer']

        self.assertEqual(
            ['voxel_layer', 'inflation_layer'],
            local_costmap_params['plugins'],
        )
        self.assertNotIn('obstacle_layer', local_costmap_params)
        self.assertEqual('nav2_costmap_2d::VoxelLayer', voxel_layer['plugin'])
        self.assertEqual('pointcloud', voxel_layer['observation_sources'])
        self.assertEqual(-0.5, voxel_layer['origin_z'])
        self.assertEqual(25, voxel_layer['z_voxels'])
        self.assertEqual('/cloud_registered_imu', voxel_layer['pointcloud']['topic'])
        self.assertEqual('PointCloud2', voxel_layer['pointcloud']['data_type'])
        self.assertTrue(voxel_layer['pointcloud']['marking'])
        self.assertTrue(voxel_layer['pointcloud']['clearing'])

    def test_mid360s_global_costmap_uses_voxel_layer_without_scan_obstacle_layer(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params_navfn_dwb.yaml'
        data = self.load_yaml(config_file)
        global_costmap_params = data['global_costmap']['global_costmap']['ros__parameters']
        voxel_layer = global_costmap_params['voxel_layer']

        self.assertEqual(
            ['static_layer', 'voxel_layer', 'inflation_layer'],
            global_costmap_params['plugins'],
        )
        self.assertNotIn('obstacle_layer', global_costmap_params)
        self.assertEqual('nav2_costmap_2d::VoxelLayer', voxel_layer['plugin'])
        self.assertEqual(-0.5, voxel_layer['origin_z'])
        self.assertEqual(25, voxel_layer['z_voxels'])
        self.assertEqual('/cloud_registered_imu', voxel_layer['pointcloud']['topic'])

    def test_scan_sources_treat_inf_ranges_as_valid_clearing_rays(self):
        for config_file in CONFIG_FILES:
            data = self.load_yaml(config_file)
            active_scan_layers = 0
            inf_valid_layers = 0

            for costmap_name in ('global_costmap', 'local_costmap'):
                params = data[costmap_name][costmap_name]['ros__parameters']
                obstacle_layer = params.get('obstacle_layer')
                if not obstacle_layer:
                    continue
                scan = obstacle_layer.get('scan', {})
                if scan.get('topic') == '/scan':
                    active_scan_layers += 1
                if scan.get('inf_is_valid') is True:
                    inf_valid_layers += 1

            expected_scan_topics = 0 if 'mid360s_robot' in str(config_file) else 2
            expected_inf_valid = 0 if 'mid360s_robot' in str(config_file) else 2
            self.assertEqual(expected_scan_topics, active_scan_layers, f'{config_file} should define the expected /scan sources')
            self.assertEqual(expected_inf_valid, inf_valid_layers, f'{config_file} should enable LaserScan Inf clearing where scan layers are used')

    def test_mid360s_rpp_config_uses_final_pose_controller_and_regulated_pure_pursuit(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params.yaml'
        data = self.load_yaml(config_file)
        controller_params = data['controller_server']['ros__parameters']
        follow_path = controller_params['FollowPath']

        self.assertEqual('navigation::FinalPoseController', follow_path['plugin'])
        self.assertEqual('nav2_regulated_pure_pursuit_controller::RegulatedPurePursuitController', follow_path['primary_controller'])
        self.assertEqual(0.5, follow_path['final_window'])
        self.assertEqual(0.05, follow_path['xy_goal_tolerance'])
        self.assertEqual(0.05, follow_path['yaw_goal_tolerance'])
        self.assertEqual(0.02, follow_path['xy_yaw_switch_margin'])
        self.assertEqual(0.03, follow_path['lateral_alignment_forward_threshold'])
        self.assertEqual(0.6, follow_path['lateral_alignment_min_heading'])
        self.assertTrue(follow_path['allow_final_reversing'])
        self.assertFalse(follow_path['allow_reversing'])
        self.assertFalse(follow_path['use_rotate_to_heading'])
        self.assertEqual(0.25, follow_path['desired_linear_vel'])
        self.assertEqual('nav2_controller::PoseProgressChecker', controller_params['progress_checker']['plugin'])
        self.assertEqual(0.02, controller_params['progress_checker']['required_movement_radius'])
        self.assertEqual(0.02, controller_params['progress_checker']['required_movement_angle'])
        self.assertEqual(30.0, controller_params['progress_checker']['movement_time_allowance'])

    def test_mid360s_rpp_config_uses_lattice_planner_for_goal_heading_approach(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params.yaml'
        data = self.load_yaml(config_file)
        grid_based = data['planner_server']['ros__parameters']['GridBased']
        global_costmap = data['global_costmap']['global_costmap']['ros__parameters']
        local_costmap = data['local_costmap']['local_costmap']['ros__parameters']
        lattice_path = pathlib.Path(grid_based['lattice_filepath'])

        self.assertEqual('nav2_smac_planner/SmacPlannerLattice', grid_based['plugin'])
        self.assertEqual(0.1, grid_based['tolerance'])
        self.assertEqual('DEFAULT', grid_based['goal_heading_mode'])
        self.assertTrue(grid_based['smooth_path'])
        self.assertFalse(grid_based['allow_reverse_expansion'])
        self.assertEqual(5.0, grid_based['rotation_penalty'])
        self.assertEqual(3.0, grid_based['cost_penalty'])
        self.assertEqual(2.0, global_costmap['inflation_layer']['cost_scaling_factor'])
        self.assertEqual(0.55, global_costmap['inflation_layer']['inflation_radius'])
        self.assertEqual(2.0, local_costmap['inflation_layer']['cost_scaling_factor'])
        self.assertEqual(0.55, local_costmap['inflation_layer']['inflation_radius'])
        self.assertNotEqual('', grid_based['lattice_filepath'])
        self.assertTrue(lattice_path.exists(), f'{lattice_path} should exist')

    def test_mid360s_rpp_config_defines_velocity_smoother_limits(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params.yaml'
        data = self.load_yaml(config_file)
        smoother = data['velocity_smoother']['ros__parameters']

        self.assertEqual(20.0, smoother['smoothing_frequency'])
        self.assertFalse(smoother['scale_velocities'])
        self.assertEqual('OPEN_LOOP', smoother['feedback'])
        self.assertEqual([0.25, 0.0, 0.6], smoother['max_velocity'])
        self.assertEqual([0.5, 0.0, 1.0], smoother['max_accel'])
        self.assertEqual([-0.5, 0.0, -1.0], smoother['max_decel'])
        self.assertEqual('/odom_lio', smoother['odom_topic'])

    def test_mid360s_rpp_nav_to_pose_clears_local_costmap_before_replanning(self):
        config_file = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'nav2_params.yaml'
        data = self.load_yaml(config_file)
        bt_params = data['bt_navigator']['ros__parameters']
        bt_path = REPO_ROOT / 'navigation' / 'config' / 'behavior_trees' / 'navigate_to_pose_wait_first.xml'

        self.assertNotIn('default_nav_to_pose_bt_xml', bt_params)
        self.assertTrue(bt_path.exists(), f'{bt_path} should exist')

        root = ET.parse(bt_path).getroot()
        self.assertIsNone(root.find('.//PipelineSequence'))
        self.assertIsNone(root.find('.//RateController'))

        follow_path = root.find(".//RecoveryNode[@name='FollowPath']")
        self.assertIsNotNone(follow_path)
        children = list(follow_path)

        self.assertEqual('FollowPath', children[0].tag)
        self.assertEqual('Sequence', children[1].tag)

        recovery_children = list(children[1])
        self.assertEqual('Wait', recovery_children[0].tag)
        self.assertEqual('5', recovery_children[0].attrib['wait_duration'])
        self.assertEqual('ClearEntireCostmap', recovery_children[1].tag)
        self.assertEqual('local_costmap/clear_entirely_local_costmap', recovery_children[1].attrib['service_name'])
        self.assertEqual('ComputePathToPose', recovery_children[2].tag)
        self.assertEqual('{goal}', recovery_children[2].attrib['goal'])
        self.assertEqual('{path}', recovery_children[2].attrib['path'])
        self.assertEqual('GridBased', recovery_children[2].attrib['planner_id'])


if __name__ == '__main__':
    unittest.main()
