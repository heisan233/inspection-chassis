#include <gtest/gtest.h>

#include "fast_lio/frame_conventions.hpp"

TEST(FrameConventionsTest, UsesNav2FriendlyDefaultFrames) {
  EXPECT_STREQ(fast_lio::kWorldFrame, "odom");
  EXPECT_STREQ(fast_lio::kBodyFrame, "imu_link");
  EXPECT_STREQ(fast_lio::kBaseFrame, "base_link");
  EXPECT_STREQ(fast_lio::kMapFrame, "map");
}
