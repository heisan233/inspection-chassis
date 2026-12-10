#include <gtest/gtest.h>

#include "open3d_loc/interface_defaults.hpp"

TEST(InterfaceDefaultsTest, UsesNavigationFriendlyDefaults) {
  EXPECT_STREQ(open3d_loc::kInputOdomTopic, "/odom_lio");
  EXPECT_STREQ(open3d_loc::kInputCloudTopic, "/cloud_registered_odom");
  EXPECT_STREQ(open3d_loc::kInitialPoseTopic, "/initialpose");
  EXPECT_STREQ(open3d_loc::kOdomToMapTopic, "/odom2map");
  EXPECT_STREQ(open3d_loc::kMapFrame, "map");
  EXPECT_STREQ(open3d_loc::kOdomFrame, "odom");
  EXPECT_STREQ(open3d_loc::kBaseFrame, "base_link");
  EXPECT_STREQ(open3d_loc::kMotionFrame, "motion_link");
}
