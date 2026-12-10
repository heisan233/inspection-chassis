#include "navigation/final_pose_controller.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <utility>

#include "nav2_core/exceptions.hpp"
#include "nav2_util/node_utils.hpp"
#include "pluginlib/class_list_macros.hpp"
#include "tf2/utils.h"
#include "tf2_geometry_msgs/tf2_geometry_msgs.hpp"

namespace navigation
{

FinalPoseController::FinalPoseController()
: primary_loader_("nav2_core", "nav2_core::Controller")
{
}

void FinalPoseController::configure(
  const rclcpp_lifecycle::LifecycleNode::WeakPtr & parent,
  std::string name,
  std::shared_ptr<tf2_ros::Buffer> tf,
  std::shared_ptr<nav2_costmap_2d::Costmap2DROS> costmap_ros)
{
  parent_ = parent;
  node_ = parent.lock();
  if (!node_) {
    throw std::runtime_error("FinalPoseController could not lock lifecycle node");
  }

  plugin_name_ = std::move(name);
  tf_ = std::move(tf);
  costmap_ros_ = std::move(costmap_ros);
  logger_ = node_->get_logger();

  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".primary_controller", rclcpp::ParameterValue(
      "nav2_regulated_pure_pursuit_controller::RegulatedPurePursuitController"));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".final_window", rclcpp::ParameterValue(final_window_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".xy_goal_tolerance", rclcpp::ParameterValue(xy_goal_tolerance_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".yaw_goal_tolerance", rclcpp::ParameterValue(yaw_goal_tolerance_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".max_linear_vel", rclcpp::ParameterValue(max_linear_vel_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".min_linear_vel", rclcpp::ParameterValue(min_linear_vel_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".max_angular_vel_xy", rclcpp::ParameterValue(max_angular_vel_xy_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".max_angular_vel_yaw", rclcpp::ParameterValue(max_angular_vel_yaw_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".k_forward", rclcpp::ParameterValue(k_forward_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".k_heading", rclcpp::ParameterValue(k_heading_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".k_yaw", rclcpp::ParameterValue(k_yaw_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".xy_yaw_blend_window", rclcpp::ParameterValue(xy_yaw_blend_window_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".k_yaw_during_xy", rclcpp::ParameterValue(k_yaw_during_xy_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".xy_yaw_switch_margin", rclcpp::ParameterValue(
      xy_yaw_switch_margin_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".lateral_alignment_forward_threshold", rclcpp::ParameterValue(
      lateral_alignment_forward_threshold_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".lateral_alignment_min_heading", rclcpp::ParameterValue(
      lateral_alignment_min_heading_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".allow_final_reversing", rclcpp::ParameterValue(
      allow_final_reversing_));
  nav2_util::declare_parameter_if_not_declared(
    node_, plugin_name_ + ".allow_reversing", rclcpp::ParameterValue(allow_reversing_));

  node_->get_parameter(plugin_name_ + ".primary_controller", primary_controller_id_);
  node_->get_parameter(plugin_name_ + ".final_window", final_window_);
  node_->get_parameter(plugin_name_ + ".xy_goal_tolerance", xy_goal_tolerance_);
  node_->get_parameter(plugin_name_ + ".yaw_goal_tolerance", yaw_goal_tolerance_);
  node_->get_parameter(plugin_name_ + ".max_linear_vel", max_linear_vel_);
  node_->get_parameter(plugin_name_ + ".min_linear_vel", min_linear_vel_);
  node_->get_parameter(plugin_name_ + ".max_angular_vel_xy", max_angular_vel_xy_);
  node_->get_parameter(plugin_name_ + ".max_angular_vel_yaw", max_angular_vel_yaw_);
  node_->get_parameter(plugin_name_ + ".k_forward", k_forward_);
  node_->get_parameter(plugin_name_ + ".k_heading", k_heading_);
  node_->get_parameter(plugin_name_ + ".k_yaw", k_yaw_);
  node_->get_parameter(plugin_name_ + ".xy_yaw_blend_window", xy_yaw_blend_window_);
  node_->get_parameter(plugin_name_ + ".k_yaw_during_xy", k_yaw_during_xy_);
  node_->get_parameter(plugin_name_ + ".xy_yaw_switch_margin", xy_yaw_switch_margin_);
  node_->get_parameter(
    plugin_name_ + ".lateral_alignment_forward_threshold",
    lateral_alignment_forward_threshold_);
  node_->get_parameter(plugin_name_ + ".lateral_alignment_min_heading", lateral_alignment_min_heading_);
  node_->get_parameter(plugin_name_ + ".allow_final_reversing", allow_final_reversing_);
  node_->get_parameter(plugin_name_ + ".allow_reversing", allow_reversing_);

  active_max_linear_vel_ = max_linear_vel_;
  primary_controller_ = primary_loader_.createSharedInstance(primary_controller_id_);
  primary_controller_->configure(parent_, plugin_name_, tf_, costmap_ros_);

  RCLCPP_INFO(
    logger_,
    "Configured FinalPoseController with primary_controller=%s final_window=%.3f "
    "xy_tolerance=%.3f yaw_tolerance=%.3f",
    primary_controller_id_.c_str(), final_window_, xy_goal_tolerance_, yaw_goal_tolerance_);
}

void FinalPoseController::cleanup()
{
  if (primary_controller_) {
    primary_controller_->cleanup();
    primary_controller_.reset();
  }
}

void FinalPoseController::activate()
{
  if (primary_controller_) {
    primary_controller_->activate();
  }
}

void FinalPoseController::deactivate()
{
  if (primary_controller_) {
    primary_controller_->deactivate();
  }
}

void FinalPoseController::setPlan(const nav_msgs::msg::Path & path)
{
  current_path_ = path;
  final_xy_mode_ = true;
  if (primary_controller_) {
    primary_controller_->setPlan(path);
  }
}

geometry_msgs::msg::TwistStamped FinalPoseController::computeVelocityCommands(
  const geometry_msgs::msg::PoseStamped & pose,
  const geometry_msgs::msg::Twist & velocity,
  nav2_core::GoalChecker * goal_checker)
{
  if (current_path_.poses.empty()) {
    throw nav2_core::PlannerException("FinalPoseController received an empty path");
  }

  geometry_msgs::msg::PoseStamped goal;
  if (!transformGoalToPoseFrame(pose, goal)) {
    return primary_controller_->computeVelocityCommands(pose, velocity, goal_checker);
  }

  const double dx = goal.pose.position.x - pose.pose.position.x;
  const double dy = goal.pose.position.y - pose.pose.position.y;
  const double xy_delta = std::hypot(dx, dy);

  if (xy_delta > final_window_) {
    final_xy_mode_ = true;
    return primary_controller_->computeVelocityCommands(pose, velocity, goal_checker);
  }

  return computeFinalPoseCommand(pose);
}

void FinalPoseController::setSpeedLimit(const double & speed_limit, const bool & percentage)
{
  if (percentage) {
    active_max_linear_vel_ = max_linear_vel_ * std::clamp(speed_limit, 0.0, 100.0) / 100.0;
  } else if (speed_limit > 0.0) {
    active_max_linear_vel_ = std::min(max_linear_vel_, speed_limit);
  } else {
    active_max_linear_vel_ = 0.0;
  }

  if (primary_controller_) {
    primary_controller_->setSpeedLimit(speed_limit, percentage);
  }
}

geometry_msgs::msg::TwistStamped FinalPoseController::computeFinalPoseCommand(
  const geometry_msgs::msg::PoseStamped & pose)
{
  geometry_msgs::msg::PoseStamped goal;
  if (!transformGoalToPoseFrame(pose, goal)) {
    throw nav2_core::PlannerException("FinalPoseController could not transform final goal");
  }

  const double robot_yaw = tf2::getYaw(pose.pose.orientation);
  const double goal_yaw = tf2::getYaw(goal.pose.orientation);
  const double dx = goal.pose.position.x - pose.pose.position.x;
  const double dy = goal.pose.position.y - pose.pose.position.y;

  const double forward_delta = std::cos(robot_yaw) * dx + std::sin(robot_yaw) * dy;
  const double lateral_delta = -std::sin(robot_yaw) * dx + std::cos(robot_yaw) * dy;
  const double xy_delta = std::hypot(forward_delta, lateral_delta);
  const double yaw_delta = normalizedAngle(goal_yaw - robot_yaw);

  geometry_msgs::msg::TwistStamped cmd;
  cmd.header = pose.header;

  if (xy_delta > xy_goal_tolerance_ + xy_yaw_switch_margin_) {
    final_xy_mode_ = true;
  } else if (xy_delta <= xy_goal_tolerance_) {
    final_xy_mode_ = false;
  }

  if (final_xy_mode_) {
    const double heading_delta = std::atan2(lateral_delta, forward_delta);
    const bool use_reverse = allow_final_reversing_ && forward_delta < 0.0;
    const double reverse_heading_delta = std::atan2(-lateral_delta, -forward_delta);
    const double motion_heading_delta = use_reverse ? reverse_heading_delta : heading_delta;
    const double signed_forward = use_reverse ? forward_delta : std::max(0.0, forward_delta);
    const bool align_lateral_target =
      std::abs(forward_delta) < lateral_alignment_forward_threshold_ &&
      std::abs(lateral_delta) > xy_goal_tolerance_ &&
      std::abs(motion_heading_delta) > lateral_alignment_min_heading_;

    if (align_lateral_target) {
      cmd.twist.angular.z = limitedAbs(
        k_heading_ * motion_heading_delta, std::min(max_angular_vel_xy_, 0.02),
        max_angular_vel_xy_);
      return cmd;
    }

    if ((forward_delta >= 0.0 || use_reverse) && active_max_linear_vel_ > 0.0) {
      cmd.twist.linear.x = limitedAbs(
        k_forward_ * signed_forward, min_linear_vel_, active_max_linear_vel_);
    }

    const double blend_range = std::max(0.001, xy_yaw_blend_window_ - xy_goal_tolerance_);
    const double yaw_blend_weight = std::clamp(
      (xy_yaw_blend_window_ - xy_delta) / blend_range, 0.0, 1.0);
    const double angular_delta =
      (1.0 - yaw_blend_weight) * k_heading_ * motion_heading_delta +
      yaw_blend_weight * k_yaw_during_xy_ * yaw_delta;

    cmd.twist.angular.z = std::clamp(
      angular_delta, -max_angular_vel_xy_, max_angular_vel_xy_);
    return cmd;
  }

  if (std::abs(yaw_delta) > yaw_goal_tolerance_) {
    cmd.twist.angular.z = limitedAbs(
      k_yaw_ * yaw_delta, std::min(max_angular_vel_yaw_, 0.02), max_angular_vel_yaw_);
  }

  return cmd;
}

bool FinalPoseController::transformGoalToPoseFrame(
  const geometry_msgs::msg::PoseStamped & pose,
  geometry_msgs::msg::PoseStamped & goal) const
{
  goal = current_path_.poses.back();
  if (goal.header.frame_id == pose.header.frame_id) {
    return true;
  }

  try {
    goal.header.stamp.sec = 0;
    goal.header.stamp.nanosec = 0;
    goal = tf_->transform(goal, pose.header.frame_id);
    return true;
  } catch (const tf2::TransformException & ex) {
    RCLCPP_WARN_THROTTLE(
      logger_, *node_->get_clock(), 1000,
      "FinalPoseController could not transform goal from %s to %s: %s",
      goal.header.frame_id.c_str(), pose.header.frame_id.c_str(), ex.what());
    return false;
  }
}

double FinalPoseController::normalizedAngle(double angle)
{
  return std::atan2(std::sin(angle), std::cos(angle));
}

double FinalPoseController::limitedAbs(double value, double min_abs, double max_abs)
{
  if (max_abs <= 0.0 || value == 0.0) {
    return 0.0;
  }

  const double sign = value > 0.0 ? 1.0 : -1.0;
  const double magnitude = std::clamp(std::abs(value), std::min(min_abs, max_abs), max_abs);
  return sign * magnitude;
}

}  // namespace navigation

PLUGINLIB_EXPORT_CLASS(navigation::FinalPoseController, nav2_core::Controller)
