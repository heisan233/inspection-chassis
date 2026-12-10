#include <gtest/gtest.h>

#include <cmath>

#include "open3d_loc/update_guard.hpp"

namespace {

Eigen::Matrix4d MakeTransform(double x, double y, double yaw_rad) {
  Eigen::Matrix4d transform = Eigen::Matrix4d::Identity();
  const double c = std::cos(yaw_rad);
  const double s = std::sin(yaw_rad);
  transform(0, 0) = c;
  transform(0, 1) = -s;
  transform(1, 0) = s;
  transform(1, 1) = c;
  transform(0, 3) = x;
  transform(1, 3) = y;
  return transform;
}

}  // namespace

TEST(UpdateGuardTest, AcceptsSmallOnlineAdjustment) {
  const auto current = MakeTransform(1.0, 2.0, 0.0);
  const auto candidate = MakeTransform(1.2, 2.1, 0.1);

  EXPECT_TRUE(open3d_loc::ShouldAcceptLocalizationUpdate(current, candidate, 1.0, 0.35));
}

TEST(UpdateGuardTest, RejectsLargeTranslationJump) {
  const auto current = MakeTransform(1.0, 2.0, 0.0);
  const auto candidate = MakeTransform(2.5, 2.0, 0.1);

  EXPECT_FALSE(open3d_loc::ShouldAcceptLocalizationUpdate(current, candidate, 1.0, 0.35));
}

TEST(UpdateGuardTest, RejectsLargeYawJump) {
  const auto current = MakeTransform(1.0, 2.0, 0.0);
  const auto candidate = MakeTransform(1.1, 2.0, 0.6);

  EXPECT_FALSE(open3d_loc::ShouldAcceptLocalizationUpdate(current, candidate, 1.0, 0.35));
}
