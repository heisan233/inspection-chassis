#ifndef NAVIGATION__FINAL_POSE_CONTROLLER_HPP_
#define NAVIGATION__FINAL_POSE_CONTROLLER_HPP_

#include <memory>
#include <string>

#include "geometry_msgs/msg/pose_stamped.hpp"
#include "geometry_msgs/msg/twist.hpp"
#include "geometry_msgs/msg/twist_stamped.hpp"
#include "nav2_core/controller.hpp"
#include "nav2_core/goal_checker.hpp"
#include "nav2_costmap_2d/costmap_2d_ros.hpp"
#include "nav_msgs/msg/path.hpp"
#include "pluginlib/class_loader.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_lifecycle/lifecycle_node.hpp"
#include "tf2_ros/buffer.h"

namespace navigation
{

class FinalPoseController : public nav2_core::Controller
{
public:
  FinalPoseController();
  ~FinalPoseController() override = default;

  void configure(
    const rclcpp_lifecycle::LifecycleNode::WeakPtr & parent,
    std::string name,
    std::shared_ptr<tf2_ros::Buffer> tf,
    std::shared_ptr<nav2_costmap_2d::Costmap2DROS> costmap_ros) override;

  void cleanup() override;
  void activate() override;
  void deactivate() override;

  void setPlan(const nav_msgs::msg::Path & path) override;

  geometry_msgs::msg::TwistStamped computeVelocityCommands(
    const geometry_msgs::msg::PoseStamped & pose,
    const geometry_msgs::msg::Twist & velocity,
    nav2_core::GoalChecker * goal_checker) override;

  void setSpeedLimit(const double & speed_limit, const bool & percentage) override;

private:
  geometry_msgs::msg::TwistStamped computeFinalPoseCommand(
    const geometry_msgs::msg::PoseStamped & pose);

  bool transformGoalToPoseFrame(
    const geometry_msgs::msg::PoseStamped & pose,
    geometry_msgs::msg::PoseStamped & goal) const;

  static double normalizedAngle(double angle);
  static double limitedAbs(double value, double min_abs, double max_abs);

  rclcpp_lifecycle::LifecycleNode::WeakPtr parent_;
  rclcpp_lifecycle::LifecycleNode::SharedPtr node_;
  std::shared_ptr<tf2_ros::Buffer> tf_;
  std::shared_ptr<nav2_costmap_2d::Costmap2DROS> costmap_ros_;
  rclcpp::Logger logger_ {rclcpp::get_logger("FinalPoseController")};

  std::string plugin_name_;
  std::string primary_controller_id_;
  pluginlib::ClassLoader<nav2_core::Controller> primary_loader_;
  nav2_core::Controller::Ptr primary_controller_;
  nav_msgs::msg::Path current_path_;

  double final_window_ {0.5};
  double xy_goal_tolerance_ {0.2};
  double yaw_goal_tolerance_ {0.05};
  double max_linear_vel_ {0.08};
  double min_linear_vel_ {0.02};
  double max_angular_vel_xy_ {0.10};
  double max_angular_vel_yaw_ {0.15};
  double k_forward_ {0.4};
  double k_heading_ {0.8};
  double k_yaw_ {0.8};
  double xy_yaw_blend_window_ {0.12};
  double k_yaw_during_xy_ {0.5};
  double xy_yaw_switch_margin_ {0.02};
  double lateral_alignment_forward_threshold_ {0.03};
  double lateral_alignment_min_heading_ {0.6};
  bool allow_final_reversing_ {true};
  bool allow_reversing_ {false};

  double active_max_linear_vel_ {0.08};
  bool final_xy_mode_ {true};
};

}  // namespace navigation

#endif  // NAVIGATION__FINAL_POSE_CONTROLLER_HPP_
