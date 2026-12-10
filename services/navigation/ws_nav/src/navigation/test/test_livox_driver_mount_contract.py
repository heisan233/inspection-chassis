import pathlib
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
LDDC_CPP = REPO_ROOT / 'livox_ros_driver2' / 'src' / 'lddc.cpp'
PUB_HANDLER_CPP = REPO_ROOT / 'livox_ros_driver2' / 'src' / 'comm' / 'pub_handler.cpp'


class LivoxDriverMountContractTest(unittest.TestCase):
    def test_imu_message_uses_driver_frame_id(self):
        source = LDDC_CPP.read_text(encoding='utf-8')
        self.assertIn('imu_msg.header.frame_id = frame_id_;', source)

    def test_imu_message_rotates_measurements_with_device_extrinsic(self):
        source = LDDC_CPP.read_text(encoding='utf-8')
        self.assertIn('ApplyExtrinsicRotation', source)
        self.assertIn('ApplyExtrinsicRotation(imu_data.gyro_x, imu_data.gyro_y, imu_data.gyro_z', source)
        self.assertIn('ApplyExtrinsicRotation(imu_data.acc_x, imu_data.acc_y, imu_data.acc_z', source)

    def test_pub_handler_logs_timestamp_source_for_diagnostics(self):
        source = PUB_HANDLER_CPP.read_text(encoding='utf-8')
        self.assertIn('Timestamp mode changed: time_type=', source)
        self.assertIn('device_time', source)
        self.assertIn('host_now_fallback', source)


if __name__ == '__main__':
    unittest.main()
