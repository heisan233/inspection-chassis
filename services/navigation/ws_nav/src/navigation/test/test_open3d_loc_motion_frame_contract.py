import pathlib
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
GLOBAL_LOCALIZATION_CPP = REPO_ROOT / 'open3d_loc' / 'src' / 'global_localization.cpp'


class Open3dLocMotionFrameContractTest(unittest.TestCase):
    def test_odom_callback_uses_base_link_pose_directly(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        self.assertIn('mat_baselink2odom_ = mat_current.matrix();', source)
        self.assertNotIn('mat_baselink2odom_ = mat_motionlink2odom * mat_baselink2motionlink_;', source)

    def test_shared_pose_matrices_are_snapshotted_under_pose_lock(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        self.assertIn('std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);', source)
        self.assertIn('Eigen::Matrix4d odom2map_snapshot = Eigen::Matrix4d::Identity();', source)
        self.assertIn('Eigen::Matrix4d odom2map_kalman_snapshot = Eigen::Matrix4d::Identity();', source)
        self.assertIn('Eigen::Matrix4d baselink2odom_snapshot = Eigen::Matrix4d::Identity();', source)
        self.assertIn('mat_baselink2map_ = mat_odom2map_ * mat_baselink2odom_;', source)
        self.assertIn('odom2map_kalman_snapshot = mat_odom2map_kalman_;', source)
        self.assertIn('Isometry3d_odom2map_kalman.matrix() = odom2map_kalman_snapshot;', source)
        self.assertIn('mat_baselink2map_kalman = odom2map_kalman_snapshot * baselink2odom_snapshot;', source)

    def test_localization_status_is_snapshotted_under_state_lock(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')

        self.assertIn('std::mutex lock_localization_state_;', source)
        self.assertIn('bool loc_initialized_snapshot = false;', source)
        self.assertIn('double loc_fitness_snapshot = 0.0;', source)
        self.assertIn('std::lock_guard<std::mutex> state_guard(lock_localization_state_);', source)
        self.assertIn('loc_initialized_snapshot = loc_initialized_;', source)
        self.assertIn('loc_fitness_snapshot = loc_fitness_;', source)
        self.assertIn('if (loc_initialized_snapshot)', source)
        self.assertIn('localization_3d_confidence_.data = loc_fitness_snapshot;', source)

    def test_online_localization_state_updates_are_guarded(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        online_source = source[
            source.index('double time_diff_loc = 5;'):
            source.index('void GloabalLocalization::StartLoc()')
        ]

        self.assertIn('const double loc_fitness_cur = eva_result2.fitness_;', online_source)
        self.assertIn('loc_fitness_ = loc_fitness_cur;', online_source)
        self.assertIn('localization_lost_lock_snapshot = localization_lost_lock_;', online_source)
        self.assertIn('consecutive_low_fitness_snapshot = consecutive_low_fitness_count_;', online_source)
        self.assertIn('if (localization_lost_lock_snapshot)', online_source)
        self.assertNotIn('if (localization_lost_lock_)', online_source)

    def test_map_to_odom_tf_is_published_by_dedicated_timer(self):
        source = GLOBAL_LOCALIZATION_CPP.read_text(encoding='utf-8')
        odom_callback_source = source[
            source.index('void GloabalLocalization::CallbackBaselink2Odom'):
            source.index('bool GloabalLocalization::LocalizationInitialize')
        ]

        self.assertIn('void PublishMapToOdomTf();', source)
        self.assertIn('rclcpp::TimerBase::SharedPtr map_to_odom_tf_timer_;', source)
        self.assertIn('double map_to_odom_tf_publish_frequency_ = 20.0;', source)
        self.assertIn('this->declare_parameter<double>("map_to_odom_tf_publish_frequency", 20.0);', source)
        self.assertIn('map_to_odom_tf_timer_ = this->create_wall_timer(', source)
        self.assertIn('std::bind(&GloabalLocalization::PublishMapToOdomTf, this)', source)
        self.assertIn('rclcpp::Time odom_stamp_snapshot;', source)
        self.assertIn('odom_stamp_snapshot = timestamp_odom_;', source)
        self.assertIn('if (odom_stamp_snapshot.seconds() == 0.0)', source)
        self.assertIn('transform_odom2map.header.stamp = odom_stamp_snapshot;', source)
        self.assertNotIn('transform_odom2map.header.stamp = this->now()', source)
        self.assertNotIn('br_odom2map_->sendTransform(transform_odom2map);', odom_callback_source)


if __name__ == '__main__':
    unittest.main()
