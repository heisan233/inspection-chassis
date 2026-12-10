#pragma once

namespace open3d_loc {

static constexpr char kInputOdomTopic[] = "/odom_lio";
static constexpr char kInputCloudTopic[] = "/cloud_registered_odom";
static constexpr char kInitialPoseTopic[] = "/initialpose";
static constexpr char kOdomToMapTopic[] = "/odom2map";

static constexpr char kMapFrame[] = "map";
static constexpr char kOdomFrame[] = "odom";
static constexpr char kBaseFrame[] = "base_link";
static constexpr char kMotionFrame[] = "motion_link";
static constexpr char kImuFrame[] = "imu_link";

}  // namespace open3d_loc
