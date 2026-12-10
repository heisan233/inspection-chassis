import pathlib
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
IMU_PROCESSING_HPP = REPO_ROOT / 'FAST_LIO' / 'src' / 'IMU_Processing.hpp'
LASER_MAPPING_CPP = REPO_ROOT / 'FAST_LIO' / 'src' / 'laserMapping.cpp'
FAST_LIO_CMAKE = REPO_ROOT / 'FAST_LIO' / 'CMakeLists.txt'
MATPLOTLIBCPP_HPP = REPO_ROOT / 'FAST_LIO' / 'include' / 'matplotlibcpp.h'
MID360S_CONFIG = REPO_ROOT / 'FAST_LIO' / 'config' / 'mid360s.yaml'


class FastLioCodeContractTest(unittest.TestCase):
    def test_fastlio_uses_multithreaded_executor_for_sensor_callbacks_and_timer(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        self.assertIn('rclcpp::executors::MultiThreadedExecutor executor;', source)
        self.assertIn('executor.add_node(node);', source)
        self.assertIn('executor.spin();', source)

    def test_imu_subscription_queue_is_large_enough_for_high_rate_livox_stream(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        self.assertIn('sub_imu_ = this->create_subscription<sensor_msgs::msg::Imu>(imu_topic, 200, imu_cbk);', source)

    def test_imu_initialization_window_is_longer_than_default_ten_frames(self):
        source = IMU_PROCESSING_HPP.read_text(encoding='utf-8')
        self.assertIn('#define MAX_INI_COUNT (50)', source)
        self.assertNotIn('#define MAX_INI_COUNT (10)', source)

    def test_fastlio_mapping_does_not_require_unused_python_development_headers(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        cmake = FAST_LIO_CMAKE.read_text(encoding='utf-8')

        self.assertNotIn('#include <Python.h>', source)
        self.assertNotIn('find_package(PythonLibs REQUIRED)', cmake)
        self.assertNotIn('${PYTHON_LIBRARIES}', cmake)
        self.assertNotIn('${PYTHON_INCLUDE_DIRS}', cmake)
        self.assertFalse(MATPLOTLIBCPP_HPP.exists())

    def test_runtime_time_logging_does_not_reserve_large_static_arrays_when_disabled(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')

        self.assertNotIn('double T1[MAXN]', source)
        self.assertNotIn('s_plot[MAXN]', source)
        self.assertNotIn('s_plot11[MAXN]', source)
        self.assertIn('struct FastLioTimeLogEntry', source)
        self.assertIn('vector<FastLioTimeLogEntry> time_log_entries;', source)
        self.assertIn('if (runtime_pos_log) time_log_entries.reserve(MAXN);', source)

    def test_runtime_log_file_failures_are_guarded(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')

        self.assertIn('FILE *fp = nullptr;', source)
        self.assertIn('if (fp == nullptr)', source)
        self.assertIn('if (fp != nullptr)', source)
        self.assertIn('runtime_pos_log = false;', source)
        self.assertIn('if (fp2 == nullptr)', source)
        self.assertIn('Failed to open FAST_LIO time log', source)

    def test_scan_baseframe_flag_has_independent_storage(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        self.assertIn('bool scan_pub_en = false, dense_pub_en = false, scan_body_pub_en = false, scan_base_pub_en = false;', source)
        self.assertIn('this->get_parameter_or<bool>("publish.scan_baseframe_pub_en", scan_base_pub_en, true);', source)
        self.assertIn('if (scan_pub_en && scan_base_pub_en)', source)
        self.assertNotIn('this->get_parameter_or<bool>("publish.scan_baseframe_pub_en", scan_body_pub_en, true);', source)

    def test_time_sync_observability_warns_when_imu_does_not_cover_lidar_frame(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        self.assertIn('constexpr double kSyncWarnThresholdSec = 0.02;', source)
        self.assertIn('constexpr double kSelfSyncTriggerThresholdSec = 0.1;', source)
        self.assertIn('EstimateLivoxFrameDurationSec(*msg)', source)
        self.assertIn('const double lidar_end_time_for_warn = last_timestamp_lidar + lidar_frame_duration_for_warn;', source)
        self.assertIn('const double imu_lag_to_lidar_end = lidar_end_time_for_warn - last_timestamp_imu;', source)
        self.assertIn('LiDAR frame is not yet covered by IMU data', source)
        self.assertNotIn('abs(last_timestamp_imu - last_timestamp_lidar) > kSyncWarnThresholdSec', source)
        self.assertNotIn('fabs(last_timestamp_imu - last_timestamp_lidar)', source)
        self.assertIn('Configured LiDAR/IMU time offset: %.6f s (time_sync_en=%s)', source)

    def test_fastlio_bounds_internal_sensor_buffers_and_drops_stale_lidar_frames(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        config = MID360S_CONFIG.read_text(encoding='utf-8')

        self.assertIn('size_t max_lidar_buffer_size = 10;', source)
        self.assertIn('size_t max_imu_buffer_size = 1000;', source)
        self.assertIn('double max_imu_lag_before_drop_sec = 0.2;', source)
        self.assertIn('bool drop_stale_lidar_enable = true;', source)
        self.assertIn('this->declare_parameter<int>("sync.max_lidar_buffer_size", 10);', source)
        self.assertIn('this->declare_parameter<int>("sync.max_imu_buffer_size", 1000);', source)
        self.assertIn('this->declare_parameter<double>("sync.max_imu_lag_before_drop", 0.2);', source)
        self.assertIn('this->declare_parameter<bool>("sync.drop_stale_lidar_enable", true);', source)
        self.assertIn('this->get_parameter_or<bool>("sync.drop_stale_lidar_enable", drop_stale_lidar_enable, true);', source)
        self.assertIn('LoadSyncQueueParameters();', source)
        self.assertIn('TrimFastLioSensorBuffers("lidar callback")', source)
        self.assertIn('TrimFastLioSensorBuffers("imu callback")', source)
        self.assertIn('if (drop_stale_lidar_enable)', source)
        self.assertIn('DropStaleLidarFramesWaitingForImu(imu_lag_to_lidar_end)', source)
        self.assertIn('size_t dropped_lidar_frames = 0;', source)
        self.assertIn('while (lidar_buffer.size() > 1 && imu_lag_to_lidar_end > max_imu_lag_before_drop_sec)', source)
        self.assertIn('Dropped stale LiDAR frames instead of waiting indefinitely for IMU coverage', source)
        self.assertIn('sync:', config)
        self.assertIn('max_lidar_buffer_size: 10', config)
        self.assertIn('max_imu_buffer_size: 1000', config)
        self.assertIn('max_imu_lag_before_drop: 0.2', config)
        self.assertIn('drop_stale_lidar_enable: true', config)

    def test_fastlio_publishes_low_rate_sync_diagnostics(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        cmake = FAST_LIO_CMAKE.read_text(encoding='utf-8')
        package = (REPO_ROOT / 'FAST_LIO' / 'package.xml').read_text(encoding='utf-8')
        config = MID360S_CONFIG.read_text(encoding='utf-8')

        self.assertIn('#include <diagnostic_msgs/msg/diagnostic_array.hpp>', source)
        self.assertIn('this->declare_parameter<bool>("sync.diagnostics_enable", true);', source)
        self.assertIn('this->declare_parameter<double>("sync.diagnostics_frequency", 1.0);', source)
        self.assertIn('pubSyncDiagnostics_ = this->create_publisher<diagnostic_msgs::msg::DiagnosticArray>("/fast_lio/sync_diagnostics", 10);', source)
        self.assertIn('sync_diagnostics_timer_ = rclcpp::create_timer(', source)
        self.assertIn('LaserMappingNode::sync_diagnostics_callback', source)
        self.assertIn('lidar_buffer_size', source)
        self.assertIn('imu_buffer_size', source)
        self.assertIn('imu_lag_to_lidar_end_sec', source)
        self.assertIn('total_dropped_lidar_frames', source)
        self.assertIn('diagnostic_msgs', cmake)
        self.assertIn('<depend>diagnostic_msgs</depend>', package)
        self.assertIn('diagnostics_enable: true', config)
        self.assertIn('diagnostics_frequency: 1.0', config)

    def test_fastlio_sync_diagnostics_does_not_subtract_mixed_clock_times(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        diagnostics_source = source[
            source.index('void sync_diagnostics_callback()'):
            source.index('void map_save_callback(')
        ]

        self.assertIn('const double now_sec = this->get_clock()->now().seconds();', diagnostics_source)
        self.assertIn('lidar_output_age_sec = now_sec - lidar_end_time;', diagnostics_source)
        self.assertNotIn('this->get_clock()->now() - get_ros_time(lidar_end_time)', diagnostics_source)

    def test_fastlio_outputs_use_lidar_frame_end_time_for_nav_stamps(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')

        self.assertIn('odomAftMapped.header.stamp = get_ros_time(lidar_end_time);', source)
        self.assertIn('trans.header.stamp = odomAftMapped.header.stamp;', source)
        self.assertIn('laserCloudmsg.header.stamp = get_ros_time(lidar_end_time);', source)
        self.assertIn('laserCloudFullRes3.header.stamp = get_ros_time(lidar_end_time);', source)
        self.assertIn('msg_body_pose.header.stamp = get_ros_time(lidar_end_time);', source)

    def test_fastlio_keeps_imu_body_frame_internal_but_publishes_base_link_odom(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')

        self.assertIn('string body_frame = fast_lio::kBodyFrame;', source)
        self.assertIn('string base_frame = fast_lio::kBaseFrame;', source)
        self.assertIn('this->declare_parameter<string>("frames.body_frame", fast_lio::kBodyFrame);', source)
        self.assertIn('this->declare_parameter<string>("frames.base_frame", fast_lio::kBaseFrame);', source)
        self.assertIn('return odom_to_body * body_to_base;', source)
        self.assertIn('const Eigen::Matrix4d odom_to_base = CurrentOdomToBase();', source)
        self.assertIn('odomAftMapped.child_frame_id = base_frame;', source)
        self.assertIn('trans.child_frame_id = base_frame;', source)
        self.assertIn('laserCloudmsg.header.frame_id = body_frame;', source)

    def test_fastlio_body_cloud_topic_matches_imu_frame_semantics(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')

        self.assertIn('"/cloud_registered_imu"', source)
        self.assertNotIn('"/cloud_registered_base"', source)

    def test_fastlio_path_uses_external_base_link_pose(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        path_source = source[
            source.index('void publish_path('):
            source.index('void h_share_model(')
        ]

        self.assertIn('const Eigen::Matrix4d odom_to_base = CurrentOdomToBase();', path_source)
        self.assertIn('set_pose_from_matrix(msg_body_pose.pose, odom_to_base);', path_source)
        self.assertNotIn('set_posestamp(msg_body_pose);', path_source)

    def test_startup_logs_compact_configuration_summary(self):
        source = LASER_MAPPING_CPP.read_text(encoding='utf-8')
        self.assertIn('FAST_LIO config summary:', source)
        self.assertIn('frames: odom=%s body=%s base=%s | topics: lidar=%s imu=%s', source)
        self.assertIn('sync: time_sync_en=%s time_offset_lidar_to_imu=%.6f', source)
        self.assertIn('mapping: det_range=%.1f fov_degree=%.1f max_iteration=%d', source)
        self.assertIn('filters: surf=%.3f map=%.3f point_filter_num=%d scan_rate=%d', source)
        self.assertIn('extrinsic: estimate=%s T=[%.4f, %.4f, %.4f]', source)


if __name__ == '__main__':
    unittest.main()
