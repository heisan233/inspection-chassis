#pragma once

#include <eigen3/Eigen/Core>

#include <cmath>

namespace open3d_loc {

inline double NormalizeAngleRadians(double angle) {
  while (angle > M_PI) {
    angle -= 2.0 * M_PI;
  }
  while (angle < -M_PI) {
    angle += 2.0 * M_PI;
  }
  return angle;
}

inline double YawFromTransform(const Eigen::Matrix4d& transform) {
  return std::atan2(transform(1, 0), transform(0, 0));
}

inline bool ShouldAcceptLocalizationUpdate(
    const Eigen::Matrix4d& current_transform,
    const Eigen::Matrix4d& candidate_transform,
    double max_translation_delta_m,
    double max_yaw_delta_rad) {
  const Eigen::Vector2d current_xy(current_transform(0, 3), current_transform(1, 3));
  const Eigen::Vector2d candidate_xy(candidate_transform(0, 3), candidate_transform(1, 3));
  const double translation_delta = (candidate_xy - current_xy).norm();
  const double yaw_delta = std::abs(NormalizeAngleRadians(
      YawFromTransform(candidate_transform) - YawFromTransform(current_transform)));

  return translation_delta <= max_translation_delta_m && yaw_delta <= max_yaw_delta_rad;
}

}  // namespace open3d_loc
