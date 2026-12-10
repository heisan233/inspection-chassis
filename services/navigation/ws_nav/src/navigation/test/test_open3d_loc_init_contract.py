import pathlib
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
GLOBAL_LOCALIZATION_CPP = REPO_ROOT / 'open3d_loc' / 'src' / 'global_localization.cpp'


class Open3dLocInitContractTest(unittest.TestCase):
    def test_constructor_waits_for_static_tf_before_aborting(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        self.assertIn('constexpr int kStaticTfLookupTimeoutMs = 3000;', source)
        self.assertIn('WaitForTfTransformToMatrix(', source)
        self.assertIn('tf_buffer_.canTransform(frame_id, child_frame_id, tf2::TimePointZero, timeout)', source)
        self.assertIn('WaitForTfTransformToMatrix(base_frame_, imu_frame_, mat_imulink2baselink_)', source)
        self.assertIn('WaitForTfTransformToMatrix(motion_frame_, base_frame_, mat_baselink2motionlink_)', source)

    def test_constructor_aborts_when_required_tf_is_missing(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        self.assertIn(
            'if (!WaitForTfTransformToMatrix(base_frame_, imu_frame_, mat_imulink2baselink_))',
            source,
        )
        self.assertIn(
            'if (!WaitForTfTransformToMatrix(motion_frame_, base_frame_, mat_baselink2motionlink_))',
            source,
        )
        self.assertIn('rclcpp::shutdown();', source)
        self.assertIn('return;', source)

    def test_constructor_aborts_after_map_load_failure_before_using_empty_map(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        map_load_source = source[
            source.index('open3d::io::ReadPointCloud(path_map, *pcd_map_ori_);'):
            source.index('if (!pcd_map_ori_->HasColors())')
        ]

        self.assertIn('read map from path: %s failed', map_load_source)
        self.assertIn('rclcpp::shutdown();', map_load_source)
        self.assertIn('return;', map_load_source)
        self.assertLess(map_load_source.index('rclcpp::shutdown();'), map_load_source.index('return;'))

    def test_initialization_only_commits_map_to_odom_after_fitness_gate(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        init_source = source[
            source.index('bool GloabalLocalization::LocalizationInitialize()'):
            source.index('void GloabalLocalization::Localization()')
        ]

        self.assertIn('Eigen::Matrix4d candidate_odom2map = reg_matrix;', init_source)
        self.assertIn('if (fitness_initial > threshold_fitness_init_)', init_source)
        self.assertIn('mat_odom2map_ = candidate_odom2map;', init_source)

        fitness_gate = init_source.index('if (fitness_initial > threshold_fitness_init_)')
        commit = init_source.index('mat_odom2map_ = candidate_odom2map;')
        self.assertLess(fitness_gate, commit)
        self.assertNotIn('mat_odom2map_ = reg_matrix;', init_source)

    def test_localization_thread_is_joined_on_shutdown(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        self.assertIn('while (rclcpp::ok() && !ShouldExitLocalization())', source)
        self.assertIn('bool ShouldExitLocalization()', source)
        self.assertIn('if (thread_loc_.joinable())', source)
        self.assertIn('thread_loc_.join();', source)

    def test_shutdown_does_not_mark_unattempted_initialization_successful(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        init_source = source[
            source.index('bool GloabalLocalization::LocalizationInitialize()'):
            source.index('void GloabalLocalization::Localization()')
        ]
        localization_source = source[
            source.index('void GloabalLocalization::Localization()'):
            source.index('void GloabalLocalization::StartLoc()')
        ]

        self.assertIn('bool initialization_succeeded = false;', init_source)
        self.assertIn('initialization_succeeded = true;', init_source)
        self.assertIn('if (!initialization_succeeded)', init_source)
        self.assertIn('return false;', init_source)
        self.assertIn('if (ShouldExitLocalization())', localization_source)
        self.assertIn('return;', localization_source)

    def test_online_localization_loop_uses_safe_timing_and_exit_guard(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        online_source = source[
            source.index('double time_diff_loc = 5;'):
            source.index('void GloabalLocalization::StartLoc()')
        ]

        self.assertIn(
            'std::chrono::high_resolution_clock::time_point time_last_loc = std::chrono::high_resolution_clock::now();',
            online_source,
        )
        self.assertIn('while (rclcpp::ok() && !ShouldExitLocalization())', online_source)
        self.assertNotIn('std::chrono::high_resolution_clock::time_point time_last_loc; ///', online_source)

    def test_localization_waits_for_odom_timestamp_through_locked_snapshot(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        wait_source = source[
            source.index('// 等待接收到第一条里程计消息'):
            source.index('// 等待接收到第一条点云消息')
        ]

        self.assertIn('rclcpp::Time first_odom_time;', wait_source)
        self.assertIn('std::lock_guard<std::mutex> timestamp_guard(lock_timestamp_);', wait_source)
        self.assertIn('first_odom_time = timestamp_odom_;', wait_source)
        self.assertIn('if (first_odom_time.seconds() != 0.0)', wait_source)
        self.assertNotIn('timestamp_odom_.seconds() == 0.0', wait_source)

    def test_online_localization_initial_timestamp_uses_locked_snapshot(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        timing_source = source[
            source.rindex('OBB_scan->color_ = Eigen::Vector3d(0, 1, 0);'):
            source.index('RCLCPP_INFO(this->get_logger(), "time_last: %f", time_last.seconds());')
        ]

        self.assertIn('rclcpp::Time time_current;', timing_source)
        self.assertIn('std::lock_guard<std::mutex> timestamp_guard(lock_timestamp_);', timing_source)
        self.assertIn('time_current = timestamp_odom_;', timing_source)
        self.assertNotIn('rclcpp::Time time_current = timestamp_odom_;', timing_source)

    def test_initial_pose_and_kalman_seed_use_pose_lock_snapshots(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        localization_source = source[
            source.index('void GloabalLocalization::Localization()'):
            source.index('if (!enable_online_localization_)')
        ]

        self.assertIn('std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);', localization_source)
        self.assertIn('mat_odom2map_ = mat_initialpose_;', localization_source)
        self.assertIn('Eigen::Matrix4d init_baselink2map = Eigen::Matrix4d::Identity();', localization_source)
        self.assertIn('init_baselink2map = mat_odom2map_ * mat_baselink2odom_;', localization_source)
        self.assertNotIn('Eigen::Matrix4d init_baselink2map = mat_odom2map_ * mat_baselink2odom_;', localization_source)

    def test_kalman_map_to_odom_is_initialized_before_publish_thread_can_read_it(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        constructor_source = source[
            source.index('GloabalLocalization::GloabalLocalization()'):
            source.index('GloabalLocalization::~GloabalLocalization()')
        ]
        localization_source = source[
            source.index('void GloabalLocalization::Localization()'):
            source.index('loc_initialized_ = true;')
        ]

        self.assertIn('mat_odom2map_kalman_ = Eigen::Matrix4d::Identity();', constructor_source)
        self.assertIn('mat_odom2map_kalman_ = mat_odom2map_;', localization_source)
        self.assertLess(
            localization_source.index('mat_odom2map_kalman_ = mat_odom2map_;'),
            localization_source.index('std::lock_guard<std::mutex> state_guard(lock_localization_state_);'),
        )

    def test_missing_initialpose_config_falls_back_to_identity_instead_of_indexing_empty_vector(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        constructor_source = source[
            source.index('GloabalLocalization::GloabalLocalization()'):
            source.index('// 读取地图')
        ]

        self.assertIn('if (initialpose_.size() == 6)', constructor_source)
        self.assertIn('Using identity initial pose.', constructor_source)
        self.assertLess(
            constructor_source.index('if (initialpose_.size() == 6)'),
            constructor_source.index('initialpose_[5]'),
        )
        self.assertLess(
            constructor_source.index('if (initialpose_.size() == 6)'),
            constructor_source.index('initialpose_[2]'),
        )

    def test_scan_debug_save_path_is_configurable_not_hardcoded_to_developer_home(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        self.assertIn('std::string save_scan_path_;', source)
        self.assertIn('this->declare_parameter<std::string>("save_scan_path"', source)
        self.assertIn('this->get_parameter("save_scan_path", save_scan_path_);', source)
        self.assertIn('open3d::io::WritePointCloud(save_scan_path_ +', source)
        self.assertNotIn('/home/carlos/mount/E/lixin/data/yq_bag/scan_submap/', source)

    def test_odometry_publishers_use_bounded_small_qos_depth(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        constructor_source = source[
            source.index('GloabalLocalization::GloabalLocalization()'):
            source.index('pub_map_ = this->create_publisher<sensor_msgs::msg::PointCloud2>')
        ]

        self.assertIn('constexpr size_t kOdomPublisherQueueDepth = 10;', source)
        self.assertIn('rclcpp::QoS odom_qos(kOdomPublisherQueueDepth);', constructor_source)
        self.assertIn('create_publisher<nav_msgs::msg::Odometry>("/baselink2map", odom_qos)', constructor_source)
        self.assertIn('create_publisher<nav_msgs::msg::Odometry>(odom_to_map_topic_, odom_qos)', constructor_source)
        self.assertNotIn('100000', constructor_source)

    def test_icp_hot_paths_do_not_use_unconditional_open3d_info_logging(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        self.assertNotIn('open3d::utility::LogInfo', source)
        self.assertIn('RCLCPP_DEBUG(this->get_logger(), "before sample, target size:', source)
        self.assertIn('RCLCPP_DEBUG(this->get_logger(), "reg_result.fitness:', source)

    def test_online_localization_cost_log_is_throttled_to_five_seconds(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        online_source = source[
            source.index('double time_diff_loc = 5;'):
            source.index('void GloabalLocalization::StartLoc()')
        ]

        self.assertNotIn('RCLCPP_INFO(this->get_logger(), "localization cost: %f ms", loc_cost);', online_source)
        self.assertEqual(
            online_source.count('RCLCPP_INFO_THROTTLE(this->get_logger(), *this->get_clock(), 5000,'),
            2,
        )
        self.assertEqual(online_source.count('"localization cost: %f ms", loc_cost'), 2)


if __name__ == '__main__':
    unittest.main()
