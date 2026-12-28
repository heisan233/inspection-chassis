#include <rclcpp/rclcpp.hpp>
#include <rclcpp/wait_for_message.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <tf2_ros/transform_broadcaster.hpp>
#include <tf2_ros/transform_listener.hpp>
#include <tf2_ros/buffer.hpp>
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>
#include <geometry_msgs/msg/transform_stamped.hpp>
#include <sensor_msgs/msg/point_cloud2.hpp>
#include <tf2_ros/static_transform_broadcaster.hpp>
#include <geometry_msgs/msg/pose_with_covariance_stamped.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <std_msgs/msg/float32.hpp>

#include <tf2_eigen/tf2_eigen.hpp>
#include <queue>
#include <cmath>
#include <chrono>
#include <algorithm>
#include <vector>
#include <stdexcept>
// #include <pcl/common/transforms.h>

#include <Eigen/Core>
#include <Eigen/Dense>
#include <open3d/Open3D.h>
#include <open3d/pipelines/registration/FastGlobalRegistration.h>

#include "open3d_registration/open3d_registration.h"
#include "open3d_conversions/open3d_conversions.h"
#include "open3d_loc/interface_defaults.hpp"
#include "open3d_loc/update_guard.hpp"

#define PI 3.1415926

namespace {
constexpr int kStaticTfLookupTimeoutMs = 3000;
constexpr size_t kOdomPublisherQueueDepth = 10;
}

class KalmanFilter
{
public:
    KalmanFilter() : processVar_(0.0), estimatedMeasVar_(0.0),
                     posteriEstimate_(0.0), posteriErrorEstimate_(1.0)
    {
    }

    void KalmanFilterInit(double processVar, double estimatedMeasVar, double posteriEstimate = 0.0, double posteriErrorEstimate = 1.0)
    {
        processVar_ = processVar;
        estimatedMeasVar_ = estimatedMeasVar;
        posteriEstimate_ = posteriEstimate;
        posteriErrorEstimate_ = posteriErrorEstimate;
    }
    void inputLatestNoisyMeasurement(double measurement)
    {
        double prioriEstimate = posteriEstimate_;
        double prioriErrorEstimate = posteriErrorEstimate_ + processVar_;

        double denominator = prioriErrorEstimate + estimatedMeasVar_;

        // 防止除零导致 NaN
        if (std::abs(denominator) < 1e-10)
        {
            // 如果分母接近零，直接使用测量值
            posteriEstimate_ = measurement;
            posteriErrorEstimate_ = 1.0;
            return;
        }

        double blendingFactor = prioriErrorEstimate / denominator;
        posteriEstimate_ = prioriEstimate + blendingFactor * (measurement - prioriEstimate);
        posteriErrorEstimate_ = (1 - blendingFactor) * prioriErrorEstimate;
    }

    double getLatestEstimatedMeasurement()
    {
        return posteriEstimate_;
    }

private:
    double processVar_;
    double estimatedMeasVar_;
    double posteriEstimate_;
    double posteriErrorEstimate_;
};

class GloabalLocalization : public rclcpp::Node
{
private:
    /* data */
public:
    GloabalLocalization();
    ~GloabalLocalization();

    /// @brief 初始化定位
    bool LocalizationInitialize();

    /// @brief 订阅fast_lio里程计信息
    void CallbackBaselink2Odom(const nav_msgs::msg::Odometry::SharedPtr baselink2odom);
    /// @brief 订阅在baselink下的点云
    void CallbackScan(const sensor_msgs::msg::PointCloud2::SharedPtr scan_in_baselink);

    /// @brief 订阅在初始位姿
    void CallbackInitialPose(const geometry_msgs::msg::PoseWithCovarianceStamped::SharedPtr initialpose);

    void StartLoc();

    void Localization();

    void PublishMapToOdomTf();

    bool ShouldExitLocalization();

    /// @brief 欧拉角转mat3x3
    /// @param euler
    /// @return
    Eigen::Matrix3d Euler2Matrix3d(const Eigen::Vector3d euler);

    /// @brief 获取tf关系到矩阵
    /// @param frame_id
    /// @param child_frame_id
    /// @param matrix
    /// @return
    bool GetTfTransformToMatrix(
        std::string frame_id, std::string child_frame_id, Eigen::Matrix4d &matrix);

    bool WaitForTfTransformToMatrix(
        std::string frame_id, std::string child_frame_id, Eigen::Matrix4d &matrix);

    /// @brief compute 3d distance between two points
    /// @param a
    /// @param b
    /// @return 距离值
    double ComputeMotionDis(const Eigen::Vector3d &a, const Eigen::Vector3d &b);

private:
    /// @brief 订阅baselink2odom,即fast_lio的里程计信息
    rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr sub_baselink2odom_;

    /// @brief 订阅当前帧点云
    rclcpp::Subscription<sensor_msgs::msg::PointCloud2>::SharedPtr sub_scan_cur_;

    /// @brief 订阅初始位姿
    rclcpp::Subscription<geometry_msgs::msg::PoseWithCovarianceStamped>::SharedPtr sub_initialpose_;

    /// @brief baselink到odom的pose表达
    nav_msgs::msg::Odometry pose_baselink2odom_;

    /// @brief bselink到odom的变换矩阵表达
    Eigen::Matrix4d mat_baselink2odom_;
    /// @brief odom到map的矩阵
    Eigen::Matrix4d mat_odom2map_;
    Eigen::Matrix4d mat_odom2map_kalman_;
    /// @brief baselink到map = mat_odom2map * mat_baselink2odom
    Eigen::Matrix4d mat_baselink2map_;
    /// @brief initialpose初始位姿
    Eigen::Matrix4d mat_initialpose_;

    std::mutex lock_mat_odom2map_;

    /// @brief baselink和运动中心
    Eigen::Matrix4d mat_baselink2motionlink_;

    /// @brief imulink到baselink
    Eigen::Matrix4d mat_imulink2baselink_;

    /// @brief 初始位姿, x, y, z, roll, pitch, yaw (单位:度degrees)
    std::vector<double> initialpose_;

    /// @brief 原始地图点云
    std::shared_ptr<open3d::geometry::PointCloud> pcd_map_ori_;
    std::shared_ptr<open3d::geometry::PointCloud> pcd_map_coarse_;
    std::shared_ptr<open3d::geometry::PointCloud> pcd_map_fine_;
    std::shared_ptr<open3d::geometry::PointCloud> pcd_map_cur_;
    std::shared_ptr<open3d::geometry::PointCloud> pcd_scan_cur_;

    /// @brief 预计算的粗地图 FPFH 特征（全局定位回退用）
    std::shared_ptr<open3d::pipelines::registration::Feature> pcd_map_coarse_fpfh_;

    /// @brief 是否启用全局定位回退（FPFH+FGR→ICP）
    bool global_localization_enabled_ = true;
    /// @brief FPFH+FGR 最大尝试次数
    int global_localization_max_attempts_ = 3;
    /// @brief FGR 粗配准最低可接受 fitness
    double global_fpfh_fitness_threshold_ = 0.1;
    /// @brief ICP 精配准后最终最低 fitness
    double global_localization_fitness_threshold_ = 0.3;

    std::queue<open3d::geometry::PointCloud> que_pcd_scan_;
    int queue_maxsize_;
    double voxelsize_coarse_;
    double voxelsize_fine_;

    /// @brief 定位配准fitness(overlap)阈值
    double threshold_fitness_;
    /// @brief 配准fitness(overlap)阈值
    double threshold_fitness_init_;

    std::thread thread_loc_;
    std::mutex lock_scan_;
    std::mutex lock_exit_;
    bool flag_exit_;

    rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr pub_baselink2map_;
    rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr pub_baselink2map_kalman_;
    rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr pub_motionlink2map_;
    rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr pub_odom2map_;
    rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr pub_odom2map_kalman_;
    rclcpp::Time timestamp_odom_;
    std::mutex lock_timestamp_;

    rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pub_map_;
    rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pub_scan_;
    rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pub_scan2map_;
    rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pub_submap_;
    rclcpp::Publisher<geometry_msgs::msg::PoseStamped>::SharedPtr pub_localization_3d_;
    rclcpp::Publisher<std_msgs::msg::Float32>::SharedPtr pub_localization_3d_confidence_;
    rclcpp::Publisher<std_msgs::msg::Float32>::SharedPtr pub_localization_3d_delay_ms_;

    geometry_msgs::msg::PoseStamped localization_3d_;
    std_msgs::msg::Float32 localization_3d_confidence_;
    std_msgs::msg::Float32 localization_3d_delay_ms_;

    std::shared_ptr<tf2_ros::TransformBroadcaster> br_odom2map_;
    std::shared_ptr<tf2_ros::StaticTransformBroadcaster> static_broadcaster_;
    rclcpp::TimerBase::SharedPtr map_to_odom_tf_timer_;

    bool save_scan_;
    std::string save_scan_path_;

    /// @brief 定位频率(定位间隔时间，多少秒1次)
    double loc_frequence_;
    double map_to_odom_tf_publish_frequency_ = 20.0;

    /// @brief source点云最大点数量
    int maxpoints_source_ = 50000;
    /// @brief target点云最大点数量
    int maxpoints_target_ = 200000;

    /// @brief 初始化成功标志
    bool loc_initialized_ = false;

    /// @brief 当前定位overlap，confidence
    double loc_fitness_;

    std::mutex lock_localization_state_;

    /// @brief 定位置信度阈值
    double confidence_loc_th_;

    /// @brief 是否启用启动后的在线持续定位
    bool enable_online_localization_ = false;
    /// @brief 初始化 ICP 最大尝试次数
    int max_initialization_attempts_ = 30;
    /// @brief ICP 配准方法：0=Point-to-Point, 1=Point-to-Plane（默认）, 2=Generalized ICP
    int icp_method_ = 1;

    /// 卡尔曼滤波器
    KalmanFilter kf_baselink_x_;
    KalmanFilter kf_baselink_y_;
    KalmanFilter kf_baselink_z_;
    KalmanFilter kalman_filter_odom2map_;

    // 0:kf_processVar 1:kf_estimatedMeasVar
    std::vector<double> kf_param_x_;
    std::vector<double> kf_param_y_;
    std::vector<double> kf_param_z_;

    /// @brief 对odom2map进行kalman滤波
    bool filter_odom2map_ = false;
    double kalman_processVar2_ = 0.0;
    double kalman_estimatedMeasVar2_ = 0.0;

    /// 1202
    /// @brief 上次更新定位时的定位值
    Eigen::Vector3d last_loc_;
    // Eigen::Vector3d cur_loc_;
    /// @brief 更新地图子图的距离,超过则更新地图子图
    double dis_updatemap_;
    /// @brief 在线定位时允许的最大平移跳变
    double max_online_translation_jump_m_;
    /// @brief 在线定位时允许的最大偏航跳变(deg)
    double max_online_yaw_jump_deg_;
    /// @brief 判定在线定位失锁的低fitness阈值
    double lost_lock_fitness_threshold_ = 0.2;
    /// @brief 连续低fitness超过该次数后进入失锁保护
    int max_consecutive_low_fitness_ = 3;
    /// @brief 当前连续低fitness计数
    int consecutive_low_fitness_count_ = 0;
    /// @brief 当前是否处于失锁保护状态
    bool localization_lost_lock_ = false;

    tf2_ros::Buffer tf_buffer_;
    std::shared_ptr<tf2_ros::TransformListener> tf_listener_;

    std::string input_odom_topic_;
    std::string input_cloud_topic_;
    std::string initial_pose_topic_;
    std::string odom_to_map_topic_;
    std::string map_frame_;
    std::string odom_frame_;
    std::string base_frame_;
    std::string motion_frame_;
    std::string imu_frame_;
};

GloabalLocalization::GloabalLocalization() : Node("global_loc_node"),
                                             tf_buffer_(this->get_clock()),
                                             tf_listener_(std::make_shared<tf2_ros::TransformListener>(tf_buffer_))
{
    flag_exit_ = false;
    loc_initialized_ = false;
    mat_baselink2odom_ = Eigen::Matrix4d::Identity();
    mat_odom2map_ = Eigen::Matrix4d::Identity();
    mat_odom2map_kalman_ = Eigen::Matrix4d::Identity();
    mat_baselink2map_ = Eigen::Matrix4d::Identity();
    mat_initialpose_ = Eigen::Matrix4d::Identity();
    last_loc_ = Eigen::Vector3d(0, 0, -5000);

    pcd_map_ori_.reset(new open3d::geometry::PointCloud);
    pcd_map_coarse_.reset(new open3d::geometry::PointCloud);
    pcd_map_cur_.reset(new open3d::geometry::PointCloud);
    pcd_scan_cur_.reset(new open3d::geometry::PointCloud);
    pcd_map_fine_.reset(new open3d::geometry::PointCloud);
    queue_maxsize_ = 5;

    this->declare_parameter<std::string>("topics.input_odom", open3d_loc::kInputOdomTopic);
    this->declare_parameter<std::string>("topics.input_cloud", open3d_loc::kInputCloudTopic);
    this->declare_parameter<std::string>("topics.initial_pose", open3d_loc::kInitialPoseTopic);
    this->declare_parameter<std::string>("topics.odom_to_map", open3d_loc::kOdomToMapTopic);
    this->declare_parameter<std::string>("frames.map", open3d_loc::kMapFrame);
    this->declare_parameter<std::string>("frames.odom", open3d_loc::kOdomFrame);
    this->declare_parameter<std::string>("frames.base", open3d_loc::kBaseFrame);
    this->declare_parameter<std::string>("frames.motion", open3d_loc::kMotionFrame);
    this->declare_parameter<std::string>("frames.imu", open3d_loc::kImuFrame);
    this->declare_parameter<double>("map_to_odom_tf_publish_frequency", 20.0);

    this->get_parameter("topics.input_odom", input_odom_topic_);
    this->get_parameter("topics.input_cloud", input_cloud_topic_);
    this->get_parameter("topics.initial_pose", initial_pose_topic_);
    this->get_parameter("topics.odom_to_map", odom_to_map_topic_);
    this->get_parameter("frames.map", map_frame_);
    this->get_parameter("frames.odom", odom_frame_);
    this->get_parameter("frames.base", base_frame_);
    this->get_parameter("frames.motion", motion_frame_);
    this->get_parameter("frames.imu", imu_frame_);
    this->get_parameter("map_to_odom_tf_publish_frequency", map_to_odom_tf_publish_frequency_);

    rclcpp::QoS odom_qos(kOdomPublisherQueueDepth);
    pub_baselink2map_ = this->create_publisher<nav_msgs::msg::Odometry>("/baselink2map", odom_qos);
    pub_baselink2map_kalman_ = this->create_publisher<nav_msgs::msg::Odometry>("/baselink2map_kalman", odom_qos);
    pub_motionlink2map_ = this->create_publisher<nav_msgs::msg::Odometry>("/motionlink2map", odom_qos);
    pub_odom2map_ = this->create_publisher<nav_msgs::msg::Odometry>(odom_to_map_topic_, odom_qos);
    pub_odom2map_kalman_ = this->create_publisher<nav_msgs::msg::Odometry>("/odom2map_kalman", odom_qos);

    pub_map_ = this->create_publisher<sensor_msgs::msg::PointCloud2>("/map", 1);
    pub_submap_ = this->create_publisher<sensor_msgs::msg::PointCloud2>("/submap", 1);
    pub_scan2map_ = this->create_publisher<sensor_msgs::msg::PointCloud2>("/scan2map", 1);
    pub_scan_ = this->create_publisher<sensor_msgs::msg::PointCloud2>("/debug_scan_cloud", 1);
    pub_localization_3d_ = this->create_publisher<geometry_msgs::msg::PoseStamped>("/localization_3d", 1);
    pub_localization_3d_confidence_ = this->create_publisher<std_msgs::msg::Float32>("/localization_3d_confidence", 1);
    pub_localization_3d_delay_ms_ = this->create_publisher<std_msgs::msg::Float32>("/localization_3d_delay_ms", 1);

    loc_frequence_ = 2.0; //
    loc_fitness_ = 0.0;
    // 注册回调函数
    sub_baselink2odom_ = this->create_subscription<nav_msgs::msg::Odometry>(
        input_odom_topic_, 50, std::bind(&GloabalLocalization::CallbackBaselink2Odom, this, std::placeholders::_1));
    sub_scan_cur_ = this->create_subscription<sensor_msgs::msg::PointCloud2>(
        input_cloud_topic_, 50, std::bind(&GloabalLocalization::CallbackScan, this, std::placeholders::_1));
    sub_initialpose_ = this->create_subscription<geometry_msgs::msg::PoseWithCovarianceStamped>(
        initial_pose_topic_, 50, std::bind(&GloabalLocalization::CallbackInitialPose, this, std::placeholders::_1));

    pose_baselink2odom_ = nav_msgs::msg::Odometry();
    pose_baselink2odom_.header.frame_id = odom_frame_;
    pose_baselink2odom_.child_frame_id = base_frame_;
    // geometry_msgs的Quaternion会被初始化为0,0,0,0,而不是正确的0,0,0,1
    pose_baselink2odom_.pose.pose.orientation.w = 1;
    RCLCPP_INFO(this->get_logger(), "pose baselink2odom:\nx: %f, y: %f, z: %f, qx: %f, \
                            qy: %f, qz: %f, qw: %f",
                pose_baselink2odom_.pose.pose.position.x,
                pose_baselink2odom_.pose.pose.position.y,
                pose_baselink2odom_.pose.pose.position.z,
                pose_baselink2odom_.pose.pose.orientation.x,
                pose_baselink2odom_.pose.pose.orientation.y,
                pose_baselink2odom_.pose.pose.orientation.z,
                pose_baselink2odom_.pose.pose.orientation.w);

    // 队列最大数量
    this->declare_parameter<int>("pcd_queue_maxsize", 5);
    this->declare_parameter<bool>("save_scan", false);
    this->declare_parameter<std::string>("save_scan_path", "/tmp/");
    /// 最大点数量限制
    this->declare_parameter<int>("maxpoints_source", 50000);
    this->declare_parameter<int>("maxpoints_target", 200000);

    // 定位间隔时间
    this->declare_parameter<double>("loc_frequence", 2.0);
    this->declare_parameter<bool>("enable_online_localization", false);
    this->declare_parameter<int>("max_initialization_attempts", 30);

    /// 定位阈值
    this->declare_parameter<double>("confidence_loc_th", 0.6);

    /// 卡尔曼参数
    this->declare_parameter<std::vector<double>>("kf_baselink2map/x", std::vector<double>(2));
    this->declare_parameter<std::vector<double>>("kf_baselink2map/y", std::vector<double>(2));
    this->declare_parameter<std::vector<double>>("kf_baselink2map/z", std::vector<double>(2));

    this->declare_parameter<bool>("filter_odom2map", false);
    this->declare_parameter<double>("kalman_processVar2", 0.02);
    this->declare_parameter<double>("kalman_estimatedMeasVar2", 0.04);
    // voxelsize
    this->declare_parameter<double>("voxelsize_coarse", 0.2);
    this->declare_parameter<double>("voxelsize_fine", 0.05);
    this->declare_parameter<double>("threshold_fitness_init", 0.9);
    this->declare_parameter<double>("threshold_fitness", 0.9);
    this->declare_parameter<double>("lost_lock_fitness_threshold", 0.2);
    this->declare_parameter<int>("max_consecutive_low_fitness", 3);
    this->declare_parameter<double>("max_online_translation_jump_m", 1.0);
    this->declare_parameter<double>("max_online_yaw_jump_deg", 20.0);
    this->declare_parameter<std::vector<double>>("initialpose", std::vector<double>());
    this->declare_parameter<double>("dis_updatemap", 1);

    // 全局定位回退参数
    this->declare_parameter<int>("icp_method", 1);
    this->declare_parameter<bool>("global_localization_enabled", true);
    this->declare_parameter<int>("global_localization_max_attempts", 3);
    this->declare_parameter<double>("global_localization_fitness_threshold", 0.3);
    this->declare_parameter<double>("global_fpfh_fitness_threshold", 0.1);

    this->get_parameter("pcd_queue_maxsize", queue_maxsize_);
    this->get_parameter("save_scan", save_scan_);
    this->get_parameter("save_scan_path", save_scan_path_);
    this->get_parameter("maxpoints_source", maxpoints_source_);
    this->get_parameter("maxpoints_target", maxpoints_target_);
    this->get_parameter("loc_frequence", loc_frequence_);
    this->get_parameter("enable_online_localization", enable_online_localization_);
    this->get_parameter("max_initialization_attempts", max_initialization_attempts_);
    this->get_parameter("confidence_loc_th", confidence_loc_th_);
    this->get_parameter("kf_baselink2map/x", kf_param_x_);
    this->get_parameter("kf_baselink2map/y", kf_param_y_);
    this->get_parameter("kf_baselink2map/z", kf_param_z_);
    this->get_parameter("filter_odom2map", filter_odom2map_);
    this->get_parameter("kalman_processVar2", kalman_processVar2_);
    this->get_parameter("kalman_estimatedMeasVar2", kalman_estimatedMeasVar2_);

    RCLCPP_INFO(this->get_logger(), "Kalman filter parameters:");
    RCLCPP_INFO(this->get_logger(), "  kf_x: [%.6f, %.6f], size: %zu",
                kf_param_x_.size() >= 1 ? kf_param_x_[0] : 0.0,
                kf_param_x_.size() >= 2 ? kf_param_x_[1] : 0.0,
                kf_param_x_.size());
    RCLCPP_INFO(this->get_logger(), "  kf_y: [%.6f, %.6f], size: %zu",
                kf_param_y_.size() >= 1 ? kf_param_y_[0] : 0.0,
                kf_param_y_.size() >= 2 ? kf_param_y_[1] : 0.0,
                kf_param_y_.size());
    RCLCPP_INFO(this->get_logger(), "  kf_z: [%.6f, %.6f], size: %zu",
                kf_param_z_.size() >= 1 ? kf_param_z_[0] : 0.0,
                kf_param_z_.size() >= 2 ? kf_param_z_[1] : 0.0,
                kf_param_z_.size());
    RCLCPP_INFO(this->get_logger(), "  filter_odom2map: %s", filter_odom2map_ ? "true" : "false");
    this->get_parameter("voxelsize_coarse", voxelsize_coarse_);
    this->get_parameter("voxelsize_fine", voxelsize_fine_);
    this->get_parameter("threshold_fitness_init", threshold_fitness_init_);
    this->get_parameter("threshold_fitness", threshold_fitness_);
    this->get_parameter("lost_lock_fitness_threshold", lost_lock_fitness_threshold_);
    this->get_parameter("max_consecutive_low_fitness", max_consecutive_low_fitness_);
    this->get_parameter("max_online_translation_jump_m", max_online_translation_jump_m_);
    this->get_parameter("max_online_yaw_jump_deg", max_online_yaw_jump_deg_);
    this->get_parameter("initialpose", initialpose_);
    this->get_parameter("dis_updatemap", dis_updatemap_);

    this->get_parameter("icp_method", icp_method_);
    this->get_parameter("global_localization_enabled", global_localization_enabled_);
    this->get_parameter("global_localization_max_attempts", global_localization_max_attempts_);
    this->get_parameter("global_localization_fitness_threshold", global_localization_fitness_threshold_);
    this->get_parameter("global_fpfh_fitness_threshold", global_fpfh_fitness_threshold_);

    for (auto i : initialpose_)
    {
        std::cout << i << " ";
    }
    std::cout << std::endl;
    if (initialpose_.size() == 6)
    {
        mat_initialpose_.block<3, 3>(0, 0) = Euler2Matrix3d(Eigen::Vector3d(initialpose_[3], initialpose_[4], initialpose_[5]));
        mat_initialpose_.block<3, 1>(0, 3) = Eigen::Vector3d(initialpose_[0], initialpose_[1], initialpose_[2]);
    }
    else
    {
        RCLCPP_WARN(this->get_logger(),
                    "Parameter initialpose must contain 6 values [x, y, z, roll, pitch, yaw], got %zu. Using identity initial pose.",
                    initialpose_.size());
    }

    // 读取地图
    std::string path_map = "";
    this->declare_parameter<std::string>("path_map", "");
    this->get_parameter("path_map", path_map);
    open3d::io::ReadPointCloud(path_map, *pcd_map_ori_);
    if (pcd_map_ori_ == nullptr || pcd_map_ori_->IsEmpty())
    {
        RCLCPP_ERROR(this->get_logger(), "read map from path: %s failed", path_map.c_str());
        rclcpp::shutdown();
        return;
    }

    if (!pcd_map_ori_->HasColors())
    {
        pcd_map_ori_->PaintUniformColor({1, 0, 0});
    }
    // pcd_map_ori_->PaintUniformColor({1, 0, 0});

    pcd_map_coarse_ = pcd_map_ori_->VoxelDownSample(voxelsize_coarse_);
    pcd_map_coarse_->EstimateNormals(open3d::geometry::KDTreeSearchParamHybrid(voxelsize_coarse_ * 2, 30));

    // 预计算粗地图 FPFH 特征，供全局定位回退时使用
    pcd_map_coarse_fpfh_ = open3d::pipelines::registration::ComputeFPFHFeature(
        *pcd_map_coarse_,
        open3d::geometry::KDTreeSearchParamHybrid(voxelsize_coarse_ * 5, 100));
    RCLCPP_INFO(this->get_logger(), "Precomputed coarse map FPFH features: 33x%zu",
                pcd_map_coarse_fpfh_->data_.cols());

    /// publish map, 用粗地图可视化，减少资源占用
    sensor_msgs::msg::PointCloud2 pc2_map;
    open3d_conversions::open3dToRos(*pcd_map_coarse_, pc2_map);
    pc2_map.header.frame_id = map_frame_;
    pc2_map.header.stamp = this->now();
    pub_map_->publish(pc2_map);

    pcd_map_fine_ = pcd_map_ori_->VoxelDownSample(voxelsize_fine_);
    pcd_map_fine_->EstimateNormals(open3d::geometry::KDTreeSearchParamHybrid(voxelsize_fine_ * 2, 30));

    if (base_frame_ != imu_frame_)
    {
        if (!WaitForTfTransformToMatrix(base_frame_, imu_frame_, mat_imulink2baselink_))
        {
            RCLCPP_ERROR(this->get_logger(), "Failed to resolve required TF %s -> %s during initialization.",
                         base_frame_.c_str(), imu_frame_.c_str());
            rclcpp::shutdown();
            return;
        }
        std::cout << "mat_imulink2baselink_:\n"
                  << mat_imulink2baselink_ << std::endl;
    }
    else
    {
        RCLCPP_INFO(this->get_logger(), "%s and %s are the same frame; using identity for imulink2baselink.",
                    base_frame_.c_str(), imu_frame_.c_str());
    }

    if (!WaitForTfTransformToMatrix(motion_frame_, base_frame_, mat_baselink2motionlink_))
    {
        RCLCPP_ERROR(this->get_logger(), "Failed to resolve required TF %s -> %s during initialization.",
                     motion_frame_.c_str(), base_frame_.c_str());
        rclcpp::shutdown();
        return;
    }
    std::cout << "mat_baselink2motionlink_:\n"
              << mat_baselink2motionlink_ << std::endl;

    RCLCPP_WARN(this->get_logger(), "initialize finished");

    br_odom2map_ = std::make_shared<tf2_ros::TransformBroadcaster>(this);
    static_broadcaster_ = std::make_shared<tf2_ros::StaticTransformBroadcaster>(this);
    const double map_to_odom_tf_publish_frequency = std::max(1.0, map_to_odom_tf_publish_frequency_);
    const auto map_to_odom_tf_period = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / map_to_odom_tf_publish_frequency));
    map_to_odom_tf_timer_ = this->create_wall_timer(
        map_to_odom_tf_period,
        std::bind(&GloabalLocalization::PublishMapToOdomTf, this));

    StartLoc();
}

GloabalLocalization::~GloabalLocalization()
{
    {
        std::lock_guard<std::mutex> guard(lock_exit_);
        flag_exit_ = true;
    }
    if (thread_loc_.joinable())
    {
        thread_loc_.join();
    }
}

void GloabalLocalization::PublishMapToOdomTf()
{
    if (!br_odom2map_)
    {
        return;
    }

    Eigen::Matrix4d odom2map_snapshot = Eigen::Matrix4d::Identity();
    rclcpp::Time odom_stamp_snapshot;
    {
        std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
        odom2map_snapshot = mat_odom2map_;
    }
    {
        std::lock_guard<std::mutex> timestamp_guard(lock_timestamp_);
        odom_stamp_snapshot = timestamp_odom_;
    }
    if (odom_stamp_snapshot.seconds() == 0.0)
    {
        return;
    }

    Eigen::Isometry3d isometry_odom2map;
    isometry_odom2map.matrix() = odom2map_snapshot;
    const auto odom2map_pose = tf2::toMsg(isometry_odom2map);

    geometry_msgs::msg::TransformStamped transform_odom2map;
    transform_odom2map.header.frame_id = map_frame_;
    transform_odom2map.child_frame_id = odom_frame_;
    transform_odom2map.header.stamp = odom_stamp_snapshot;
    transform_odom2map.transform.translation.x = odom2map_pose.position.x;
    transform_odom2map.transform.translation.y = odom2map_pose.position.y;
    transform_odom2map.transform.translation.z = odom2map_pose.position.z;
    transform_odom2map.transform.rotation = odom2map_pose.orientation;
    br_odom2map_->sendTransform(transform_odom2map);
}

Eigen::Matrix3d GloabalLocalization::Euler2Matrix3d(const Eigen::Vector3d euler)
{
    Eigen::Matrix3d mat3d;
    // convert degrees to radians
    auto eulerAngle = euler / 180 * M_PI;
    Eigen::AngleAxisd rollAngle(Eigen::AngleAxisd(eulerAngle[0], Eigen::Vector3d::UnitX()));
    Eigen::AngleAxisd pitchAngle(Eigen::AngleAxisd(eulerAngle[1], Eigen::Vector3d::UnitY()));
    Eigen::AngleAxisd yawAngle(Eigen::AngleAxisd(eulerAngle[2], Eigen::Vector3d::UnitZ()));
    mat3d = rollAngle * pitchAngle * yawAngle;
    return mat3d;
}
bool GloabalLocalization::GetTfTransformToMatrix(std::string frame_id, std::string child_frame_id, Eigen::Matrix4d &matrix)
{
    // 获取pose
    geometry_msgs::msg::TransformStamped pose_;
    try
    {
        pose_ = tf_buffer_.lookupTransform(frame_id, child_frame_id, rclcpp::Time(0));
    }
    catch (tf2::TransformException &e)
    {
        RCLCPP_ERROR(this->get_logger(), "[GetTransformMatrix]: %s", e.what());
        return false;
    }

    Eigen::Vector3d translation = Eigen::Vector3d(pose_.transform.translation.x, pose_.transform.translation.y, pose_.transform.translation.z);
    Eigen::Quaterniond quat = Eigen::Quaterniond::Identity();

    quat = Eigen::Quaterniond(pose_.transform.rotation.w,
                              pose_.transform.rotation.x,
                              pose_.transform.rotation.y,
                              pose_.transform.rotation.z);
    Eigen::Matrix3d rotation = quat.matrix();

    matrix = Eigen::Matrix4d::Identity();
    matrix.block<3, 3>(0, 0) = rotation;
    matrix.matrix().block<3, 1>(0, 3) = translation;
    return true;
}

bool GloabalLocalization::WaitForTfTransformToMatrix(std::string frame_id, std::string child_frame_id, Eigen::Matrix4d &matrix)
{
    const tf2::Duration timeout = std::chrono::milliseconds(kStaticTfLookupTimeoutMs);
    try
    {
        if (!tf_buffer_.canTransform(frame_id, child_frame_id, tf2::TimePointZero, timeout))
        {
            RCLCPP_ERROR(this->get_logger(), "Timed out waiting for required TF %s -> %s after %d ms.",
                         frame_id.c_str(), child_frame_id.c_str(), kStaticTfLookupTimeoutMs);
            return false;
        }
    }
    catch (tf2::TransformException &e)
    {
        RCLCPP_ERROR(this->get_logger(), "[WaitForTransformMatrix]: %s", e.what());
        return false;
    }
    return GetTfTransformToMatrix(frame_id, child_frame_id, matrix);
}

void GloabalLocalization::CallbackBaselink2Odom(const nav_msgs::msg::Odometry::SharedPtr baselink2odom)
{
    auto odom_cbk_s = std::chrono::high_resolution_clock::now();
    lock_timestamp_.lock();
    timestamp_odom_ = baselink2odom->header.stamp;
    lock_timestamp_.unlock();
    Eigen::Isometry3d mat_current = Eigen::Isometry3d::Identity();
    tf2::fromMsg(baselink2odom->pose.pose, mat_current);
    Eigen::Matrix4d odom2map_snapshot = Eigen::Matrix4d::Identity();
    Eigen::Matrix4d odom2map_kalman_snapshot = Eigen::Matrix4d::Identity();
    Eigen::Matrix4d baselink2odom_snapshot = Eigen::Matrix4d::Identity();
    Eigen::Matrix4d baselink2map_snapshot = Eigen::Matrix4d::Identity();
    {
        std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
        mat_baselink2odom_ = mat_current.matrix();
        mat_baselink2map_ = mat_odom2map_ * mat_baselink2odom_;
        odom2map_snapshot = mat_odom2map_;
        odom2map_kalman_snapshot = mat_odom2map_kalman_;
        baselink2odom_snapshot = mat_baselink2odom_;
        baselink2map_snapshot = mat_baselink2map_;
    }

    Eigen::Isometry3d Isometry3d_baselink2map;
    Isometry3d_baselink2map.matrix() = baselink2map_snapshot;
    nav_msgs::msg::Odometry baselink2map;
    baselink2map.pose.pose = tf2::toMsg(Isometry3d_baselink2map);
    baselink2map.header.frame_id = map_frame_;
    baselink2map.child_frame_id = base_frame_;
    baselink2map.header.stamp = baselink2odom->header.stamp;
    pub_baselink2map_->publish(baselink2map);

    Eigen::Isometry3d Isometry3d_odom2map;
    Isometry3d_odom2map.matrix() = odom2map_snapshot;
    nav_msgs::msg::Odometry odom2map;
    odom2map.pose.pose = tf2::toMsg(Isometry3d_odom2map);
    odom2map.header.frame_id = map_frame_;
    odom2map.child_frame_id = odom_frame_;
    odom2map.header.stamp = baselink2odom->header.stamp;
    pub_odom2map_->publish(odom2map);

    bool loc_initialized_snapshot = false;
    double loc_fitness_snapshot = 0.0;
    {
        std::lock_guard<std::mutex> state_guard(lock_localization_state_);
        loc_initialized_snapshot = loc_initialized_;
        loc_fitness_snapshot = loc_fitness_;
    }

    /// 卡尔曼滤波 - 只在定位初始化完成后执行
    if (loc_initialized_snapshot)
    {
        Eigen::Matrix4d mat_baselink2map_kalman = Eigen::Matrix4d::Identity();

        if (filter_odom2map_)
        {
            Eigen::Isometry3d Isometry3d_odom2map_kalman;
            Isometry3d_odom2map_kalman.matrix() = odom2map_kalman_snapshot;
            nav_msgs::msg::Odometry odom2map_kalman;
            odom2map_kalman.pose.pose = tf2::toMsg(Isometry3d_odom2map_kalman);
            odom2map_kalman.header.frame_id = map_frame_;
            odom2map_kalman.child_frame_id = odom_frame_ + "_kalman";
            odom2map_kalman.header.stamp = baselink2odom->header.stamp;
            pub_odom2map_kalman_->publish(odom2map_kalman);

            kf_baselink_z_.inputLatestNoisyMeasurement((odom2map_kalman_snapshot * baselink2odom_snapshot)(2, 3));
            mat_baselink2map_kalman = odom2map_kalman_snapshot * baselink2odom_snapshot;
        }
        else
        {
            double input_x = baselink2map_snapshot(0, 3);
            double input_y = baselink2map_snapshot(1, 3);
            double input_z = baselink2map_snapshot(2, 3);

            kf_baselink_x_.inputLatestNoisyMeasurement(input_x);
            kf_baselink_y_.inputLatestNoisyMeasurement(input_y);
            kf_baselink_z_.inputLatestNoisyMeasurement(input_z);
            mat_baselink2map_kalman = baselink2map_snapshot;

            RCLCPP_DEBUG(this->get_logger(), "KF input: x=%.3f, y=%.3f, z=%.3f", input_x, input_y, input_z);
        }

        double filtered_z = kf_baselink_z_.getLatestEstimatedMeasurement();

        // 验证结果是否有效（检查 NaN）
        if (std::isnan(filtered_z))
        {
            RCLCPP_WARN_THROTTLE(this->get_logger(), *this->get_clock(), 1000,
                                 "Kalman filter returned NaN (input was: %.3f), using unfiltered value",
                                 mat_baselink2map_kalman(2, 3));
            mat_baselink2map_kalman(2, 3) = baselink2map_snapshot(2, 3);
        }
        else
        {
            mat_baselink2map_kalman(2, 3) = filtered_z;
        }
        Eigen::Isometry3d Isometry3d_baselink2map_kalman;
        Isometry3d_baselink2map_kalman.matrix() = mat_baselink2map_kalman;
        nav_msgs::msg::Odometry baselink2map_kalman;
        baselink2map_kalman.pose.pose = tf2::toMsg(Isometry3d_baselink2map_kalman);
        baselink2map_kalman.header.frame_id = map_frame_;
        // baselink2map_kalman.child_frame_id = "base_link_kalman";
        baselink2map_kalman.header.stamp = baselink2odom->header.stamp;
        pub_baselink2map_kalman_->publish(baselink2map_kalman);

        Eigen::Matrix4d mat_motionlink2map = mat_baselink2map_kalman * mat_baselink2motionlink_.inverse();
        Eigen::Isometry3d Isometry3d_motionlink2map;
        Isometry3d_motionlink2map.matrix() = mat_motionlink2map;
        nav_msgs::msg::Odometry motionlink2map;
        motionlink2map.pose.pose = tf2::toMsg(Isometry3d_motionlink2map);
        motionlink2map.header.frame_id = map_frame_;
        // baselink2map_kalman.child_frame_id = "base_link_kalman";
        motionlink2map.header.stamp = baselink2odom->header.stamp;
        pub_motionlink2map_->publish(motionlink2map);

        localization_3d_confidence_.data = loc_fitness_snapshot;
        pub_localization_3d_confidence_->publish(localization_3d_confidence_);
        localization_3d_delay_ms_.data = (this->now() - baselink2odom->header.stamp).seconds() * 1000.0;
        pub_localization_3d_delay_ms_->publish(localization_3d_delay_ms_);
        localization_3d_.header.frame_id = map_frame_;
        localization_3d_.header.stamp = baselink2odom->header.stamp;
        localization_3d_.pose = motionlink2map.pose.pose;
        pub_localization_3d_->publish(localization_3d_);
    }
}
void GloabalLocalization::CallbackScan(
    const sensor_msgs::msg::PointCloud2::SharedPtr scan_in_baselink)
{
    auto cbk_s = std::chrono::high_resolution_clock::now();
    open3d::geometry::PointCloud pcd_recieved;
    // 单帧转换为open3d，几百us
    sensor_msgs::msg::PointCloud2::ConstSharedPtr const_scan_ptr = scan_in_baselink;
    open3d_conversions::rosToOpen3d(const_scan_ptr, pcd_recieved);
    // 入队列
    // pcd_recieved
    if (que_pcd_scan_.size() >= static_cast<size_t>(queue_maxsize_))
    {
        std::queue<open3d::geometry::PointCloud> que_temp;
        lock_scan_.lock();
        pcd_scan_cur_->Clear();
        while (!que_pcd_scan_.empty())
        {
            *pcd_scan_cur_ += que_pcd_scan_.front();
            que_temp.push(que_pcd_scan_.front());
            que_pcd_scan_.pop();
        }
        lock_scan_.unlock();
        while (!que_temp.empty())
        {
            que_pcd_scan_.push(que_temp.front());
            que_temp.pop();
        }
        // 丢弃一个最旧的数据
        que_pcd_scan_.pop();
    }
    // 放入最新数据
    que_pcd_scan_.push(pcd_recieved);

    auto cbk_e = std::chrono::high_resolution_clock::now();
}

bool GloabalLocalization::LocalizationInitialize()
{
    /// 裁剪后的地图
    std::shared_ptr<open3d::geometry::PointCloud> map_coarse_crop(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> map_fine_crop(new open3d::geometry::PointCloud);

    /// 当前环境感知子图点云
    std::shared_ptr<open3d::geometry::PointCloud> pcd_scan(new open3d::geometry::PointCloud);
    /// 环境感知子图转换到地图坐标系
    std::shared_ptr<open3d::geometry::PointCloud> pcd_scan2map(new open3d::geometry::PointCloud);

    /// 用于配准的source target
    std::shared_ptr<open3d::geometry::PointCloud> source(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> target(new open3d::geometry::PointCloud);

    /// cropbox,用于裁剪地图和当前环境感知子图
    std::shared_ptr<open3d::geometry::OrientedBoundingBox> OBB_map(new open3d::geometry::OrientedBoundingBox);
    std::shared_ptr<open3d::geometry::OrientedBoundingBox> OBB_scan(new open3d::geometry::OrientedBoundingBox);

    /// 当前baselink到odom(camera_init)和map坐标系的关系
    Eigen::Matrix4d mat_baselink2odom_cur = Eigen::Matrix4d::Identity();
    Eigen::Matrix4d mat_baselink2map_cur = Eigen::Matrix4d::Identity();

    /// 固定感知子图/历史地图子图大小
    OBB_map->extent_ = Eigen::Vector3d(60, 60, 40);
    OBB_map->color_ = Eigen::Vector3d(1, 0.5, 0);
    OBB_scan->extent_ = Eigen::Vector3d(60, 60, 40);
    OBB_scan->color_ = Eigen::Vector3d(0, 1, 0);

    double fitness_initial; /// overlap
    double loc_cost = 0;    /// 定位耗时(ms)
    int count_success = 0;
    int attempt_count = 0;
    bool initialization_succeeded = false;
    fitness_initial = 0.0;
    while (rclcpp::ok() && !ShouldExitLocalization())
    {
        auto loc_s = std::chrono::high_resolution_clock::now(); /// 开始定位计时
        lock_scan_.lock();
        if (pcd_scan_cur_->IsEmpty())
        {
            lock_scan_.unlock();
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            continue;
        }
        else
        {
            *pcd_scan = *pcd_scan_cur_;
            lock_scan_.unlock();

            Eigen::Matrix4d reg_matrix = Eigen::Matrix4d::Identity();
            {
                std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
                mat_baselink2odom_cur = mat_baselink2odom_;
                mat_baselink2map_cur = mat_baselink2map_;
                reg_matrix = mat_odom2map_;
            }

            /// 将cropbox转换到对应位置进行裁剪点云
            OBB_map->center_ = mat_baselink2map_cur.block<3, 1>(0, 3);
            OBB_map->R_ = mat_baselink2map_cur.block<3, 3>(0, 0);
            OBB_scan->center_ = mat_baselink2odom_cur.block<3, 1>(0, 3);
            OBB_scan->R_ = mat_baselink2odom_cur.block<3, 3>(0, 0);
            *map_fine_crop = *pcd_map_fine_->Crop(*OBB_map);

            /// 配准计时
            auto reg0_s = std::chrono::high_resolution_clock::now();

            *target = *map_fine_crop;
            RCLCPP_DEBUG(this->get_logger(), "before sample, target size: %zu, has normal: %s",
                         target->points_.size(), target->HasNormals() ? "true" : "false");
            if (target->points_.size() > static_cast<size_t>(maxpoints_target_))
            {
                target = target->RandomDownSample(double(maxpoints_target_) / target->points_.size());
            }
            RCLCPP_DEBUG(this->get_logger(), "after sample, target size: %zu, has normal: %s",
                         target->points_.size(), target->HasNormals() ? "true" : "false");

            source = pcd_scan->Crop(*OBB_scan);
            RCLCPP_DEBUG(this->get_logger(), "source size: %zu, has normal: %s",
                         source->points_.size(), source->HasNormals() ? "true" : "false");
            if (source->points_.size() > static_cast<size_t>(maxpoints_source_))
            {
                source = source->RandomDownSample(double(maxpoints_source_) / source->points_.size());
            }
            RCLCPP_DEBUG(this->get_logger(), "source size: %zu, has normal: %s",
                         source->points_.size(), source->HasNormals() ? "true" : "false");

            source->Transform(reg_matrix);
            *pcd_scan2map = *source;

            // auto multiScale_reg_matrix = pcd_tools::RegistrationMultiScaleIcp(source, target, voxelsize_fine_, 1, {1, 2, 4});
            Eigen::Matrix4d candidate_odom2map = reg_matrix;
            try
            {
                auto multiScale_reg_matrix = pcd_tools::RegistrationMultiScaleIcp(source, target, voxelsize_fine_, icp_method_, {1, 2, 3});
                reg_matrix = multiScale_reg_matrix * reg_matrix;
                candidate_odom2map = reg_matrix;
                source->Transform(multiScale_reg_matrix);
                auto eva_result_coarse = open3d::pipelines::registration::EvaluateRegistration(*source, *target, voxelsize_fine_ * 3);
                RCLCPP_DEBUG(this->get_logger(), "eva fitness: %.3f", eva_result_coarse.fitness_);
                fitness_initial = eva_result_coarse.fitness_;
            }
            catch (const std::exception& e)
            {
                RCLCPP_WARN(this->get_logger(),
                            "ICP attempt %d/%d threw exception: %s",
                            attempt_count, max_initialization_attempts_, e.what());
                fitness_initial = 0.0;
            }
            attempt_count += 1;
            *pcd_scan2map = *source;
            auto loc_e = std::chrono::high_resolution_clock::now(); /// 结束定位计时
            loc_cost = std::chrono::duration_cast<std::chrono::microseconds>(loc_e - loc_s).count() / 1000.0;
            RCLCPP_INFO(this->get_logger(), "localization cost: %f ms", loc_cost);

            if (fitness_initial > threshold_fitness_init_)
            {
                count_success += 1;
                RCLCPP_INFO(this->get_logger(),
                            "ICP initialization attempt %d/%d succeeded: fitness=%.3f threshold=%.3f consecutive_success=%d/2",
                            attempt_count, max_initialization_attempts_, fitness_initial, threshold_fitness_init_, count_success);
                /// 连续两次定位成功后定位初始化成功
                if (count_success >= 2)
                {
                    std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
                    mat_odom2map_ = candidate_odom2map;
                    initialization_succeeded = true;
                    RCLCPP_INFO(this->get_logger(),
                                "ICP initialization succeeded after %d attempts with final fitness %.3f",
                                attempt_count, fitness_initial);
                    break;
                }
            }
            else
            {
                RCLCPP_WARN(this->get_logger(),
                            "ICP initialization attempt %d/%d failed: fitness=%.3f threshold=%.3f consecutive_success reset",
                            attempt_count, max_initialization_attempts_, fitness_initial, threshold_fitness_init_);
                count_success = 0;
            }

            if (attempt_count >= max_initialization_attempts_)
            {
                RCLCPP_ERROR(this->get_logger(),
                             "ICP initialization failed after %d attempts, last fitness %.3f below threshold %.3f",
                             attempt_count, fitness_initial, threshold_fitness_init_);

                // === 全局定位回退 (FPFH + FGR → ICP) ===
                if (!global_localization_enabled_)
                {
                    RCLCPP_WARN(this->get_logger(), "Global localization fallback is disabled");
                    return false;
                }

                if (!pcd_map_coarse_fpfh_ || pcd_map_coarse_fpfh_->data_.cols() == 0)
                {
                    RCLCPP_ERROR(this->get_logger(), "Coarse map FPFH features not available");
                    return false;
                }

                RCLCPP_WARN(this->get_logger(),
                            "ICP initialization exhausted, attempting global localization (FPFH+FGR→ICP) up to %d times",
                            global_localization_max_attempts_);

                // 收集所有通过的候选，选 fitness 最高的
                struct Candidate
                {
                    double fitness;
                    Eigen::Matrix4d transform;
                };
                std::vector<Candidate> candidates;

                for (int global_attempt = 0; global_attempt < global_localization_max_attempts_; ++global_attempt)
                {
                    RCLCPP_INFO(this->get_logger(), "Global localization attempt %d/%d",
                                global_attempt + 1, global_localization_max_attempts_);

                    // 1. 降采样当前扫描到粗分辨率
                    auto scan_global = pcd_scan->VoxelDownSample(voxelsize_coarse_);
                    if (scan_global->IsEmpty())
                    {
                        RCLCPP_WARN(this->get_logger(), "Scan empty after coarse downsampling");
                        continue;
                    }

                    // 2. 计算法线和 FPFH 特征
                    scan_global->EstimateNormals(
                        open3d::geometry::KDTreeSearchParamHybrid(voxelsize_coarse_ * 2, 30));
                    auto scan_fpfh = open3d::pipelines::registration::ComputeFPFHFeature(
                        *scan_global,
                        open3d::geometry::KDTreeSearchParamHybrid(voxelsize_coarse_ * 5, 100));

                    // 3. Fast Global Registration (FGR) 粗配准
                    // FGR 的 fitness 是特征空间内点比，非几何重叠率，仅作参考
                    open3d::pipelines::registration::FastGlobalRegistrationOption fgr_option;
                    fgr_option.division_factor_ = 1.4;
                    fgr_option.maximum_correspondence_distance_ = 0.1;
                    fgr_option.iteration_number_ = 128;
                    fgr_option.tuple_test_ = true;

                    try
                    {
                        auto fgr_result =
                            open3d::pipelines::registration::FastGlobalRegistrationBasedOnFeatureMatching(
                                *scan_global, *pcd_map_coarse_,
                                *scan_fpfh, *pcd_map_coarse_fpfh_,
                                fgr_option);

                        RCLCPP_INFO(this->get_logger(),
                                    "FGR result: fitness=%.3f, rmse=%.3f",
                                    fgr_result.fitness_, fgr_result.inlier_rmse_);

                        // 4. 多尺度 ICP 精配准
                        auto source_for_icp = std::make_shared<open3d::geometry::PointCloud>(*scan_global);
                        source_for_icp->Transform(fgr_result.transformation_);

                        auto icp_delta = pcd_tools::RegistrationMultiScaleIcp(
                            source_for_icp, pcd_map_coarse_,
                            voxelsize_coarse_, icp_method_, {1.0, 2.0, 4.0});

                        Eigen::Matrix4d global_odom2map = icp_delta * fgr_result.transformation_;

                        // 5. 评估最终结果
                        auto scan_eval = std::make_shared<open3d::geometry::PointCloud>(*scan_global);
                        scan_eval->Transform(global_odom2map);
                        auto eva_result = open3d::pipelines::registration::EvaluateRegistration(
                            *scan_eval, *pcd_map_coarse_, voxelsize_coarse_ * 3);

                        RCLCPP_INFO(this->get_logger(),
                                    "Global localization after ICP: fitness=%.3f, rmse=%.3f",
                                    eva_result.fitness_, eva_result.inlier_rmse_);

                        if (eva_result.fitness_ >= global_localization_fitness_threshold_)
                        {
                            candidates.push_back({eva_result.fitness_, global_odom2map});
                            RCLCPP_INFO(this->get_logger(),
                                        "Candidate %zu accepted: fitness=%.3f",
                                        candidates.size(), eva_result.fitness_);
                        }
                        else
                        {
                            RCLCPP_WARN(this->get_logger(),
                                        "Global localization attempt %d/%d: final fitness %.3f < threshold %.3f",
                                        global_attempt + 1, global_localization_max_attempts_,
                                        eva_result.fitness_, global_localization_fitness_threshold_);
                        }
                    }
                    catch (const std::exception& e)
                    {
                        RCLCPP_WARN(this->get_logger(),
                                    "Global localization FGR/ICP attempt threw exception: %s",
                                    e.what());
                    }
                }

                if (candidates.empty())
                {
                    RCLCPP_ERROR(this->get_logger(),
                                 "All %d global localization attempts failed",
                                 global_localization_max_attempts_);
                    return false;
                }

                // 候选一致性校验：2+ 候选时需要至少一对位置在阈值内
                constexpr double kConsensusRadius = 5.0;  // 米
                if (candidates.size() >= 2)
                {
                    bool any_pair_ok = false;
                    for (size_t i = 0; i < candidates.size() && !any_pair_ok; ++i)
                    {
                        for (size_t j = i + 1; j < candidates.size(); ++j)
                        {
                            Eigen::Vector3d pi(candidates[i].transform(0, 3),
                                                candidates[i].transform(1, 3),
                                                candidates[i].transform(2, 3));
                            Eigen::Vector3d pj(candidates[j].transform(0, 3),
                                                candidates[j].transform(1, 3),
                                                candidates[j].transform(2, 3));
                            double dist = (pi - pj).norm();
                            RCLCPP_INFO(this->get_logger(),
                                        "Candidate %zu vs %zu: dist=%.2fm, fitness=%.3f vs %.3f",
                                        i + 1, j + 1, dist,
                                        candidates[i].fitness, candidates[j].fitness);
                            if (dist <= kConsensusRadius)
                            {
                                any_pair_ok = true;
                                break;
                            }
                        }
                    }

                    if (!any_pair_ok)
                    {
                        RCLCPP_ERROR(this->get_logger(),
                                     "All candidate pairs disagree beyond %.1fm — "
                                     "environment may be ambiguous, rejecting global localization",
                                     kConsensusRadius);
                        return false;
                    }
                }

                // 通过一致性校验，选 fitness 最高的候选
                auto best = std::max_element(candidates.begin(), candidates.end(),
                    [](const Candidate& a, const Candidate& b) { return a.fitness < b.fitness; });

                {
                    std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
                    mat_odom2map_ = best->transform;
                }
                initialization_succeeded = true;

                RCLCPP_WARN(this->get_logger(),
                            "Global localization succeeded: %zu/%d candidates passed consensus check, "
                            "selected best fitness=%.3f, pos=(%.2f, %.2f, %.2f)",
                            candidates.size(), global_localization_max_attempts_,
                            best->fitness,
                            best->transform(0, 3), best->transform(1, 3), best->transform(2, 3));

                // 全局定位成功，退出外层 while 循环
                break;
            }
        }
    }

    if (!initialization_succeeded)
    {
        RCLCPP_WARN(this->get_logger(), "ICP initialization stopped before reaching the success gate");
        return false;
    }

    RCLCPP_INFO(this->get_logger(), "Localization initialization succeeded");
    return true;
}
void GloabalLocalization::Localization()
{
    RCLCPP_INFO(this->get_logger(), "wait for odom_lio");
    // 等待接收到第一条里程计消息（通过检查timestamp是否有效）
    while (rclcpp::ok() && !ShouldExitLocalization())
    {
        rclcpp::Time first_odom_time;
        {
            std::lock_guard<std::mutex> timestamp_guard(lock_timestamp_);
            first_odom_time = timestamp_odom_;
        }
        if (first_odom_time.seconds() != 0.0)
        {
            break;
        }
        RCLCPP_INFO_THROTTLE(this->get_logger(), *this->get_clock(), 2000, "Waiting for odom_lio...");
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    if (ShouldExitLocalization())
    {
        return;
    }
    RCLCPP_INFO(this->get_logger(), "Received odom_lio");

    RCLCPP_INFO(this->get_logger(), "wait for cloud_registered_odom");
    // 等待接收到第一条点云消息（通过检查pcd_scan_cur_是否为空）
    while (rclcpp::ok() && !ShouldExitLocalization())
    {
        lock_scan_.lock();
        bool has_scan = !pcd_scan_cur_->IsEmpty();
        lock_scan_.unlock();
        if (has_scan)
        {
            break;
        }
        RCLCPP_INFO_THROTTLE(this->get_logger(), *this->get_clock(), 2000, "Waiting for cloud_registered_odom...");
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    if (ShouldExitLocalization())
    {
        return;
    }
    RCLCPP_INFO(this->get_logger(), "Received cloud_registered_odom");

    // initialize
    /****初始化定位****/
    {
        std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
        mat_odom2map_ = mat_initialpose_; /// 初始位姿，从目前是从配置文件给
    }
    if (!LocalizationInitialize())
    {
        RCLCPP_ERROR(this->get_logger(), "Localization initialization aborted; map->odom will remain at the initial pose");
        return;
    }

    /// 卡尔曼滤波初始化
    /// 使用当前 baselink2map 位置初始化卡尔曼滤波器
    Eigen::Matrix4d init_baselink2map = Eigen::Matrix4d::Identity();
    {
        std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
        init_baselink2map = mat_odom2map_ * mat_baselink2odom_;
        mat_odom2map_kalman_ = mat_odom2map_;
    }
    double init_x = init_baselink2map(0, 3);
    double init_y = init_baselink2map(1, 3);
    double init_z = init_baselink2map(2, 3);

    RCLCPP_INFO(this->get_logger(), "Initializing Kalman filters with position: x=%.3f, y=%.3f, z=%.3f",
                init_x, init_y, init_z);

    // 检查参数数组大小是否有效
    if (kf_param_x_.size() >= 2 && kf_param_y_.size() >= 2 && kf_param_z_.size() >= 2)
    {
        kf_baselink_x_.KalmanFilterInit(kf_param_x_[0], kf_param_x_[1], init_x, 1);
        kf_baselink_y_.KalmanFilterInit(kf_param_y_[0], kf_param_y_[1], init_y, 1);
        kf_baselink_z_.KalmanFilterInit(kf_param_z_[0], kf_param_z_[1], init_z, 1);
        RCLCPP_INFO(this->get_logger(), "Kalman filters initialized: x[%.6f,%.6f], y[%.6f,%.6f], z[%.6f,%.6f]",
                    kf_param_x_[0], kf_param_x_[1], kf_param_y_[0], kf_param_y_[1],
                    kf_param_z_[0], kf_param_z_[1]);
    }
    else
    {
        RCLCPP_ERROR(this->get_logger(), "Invalid Kalman filter parameters! x_size=%zu, y_size=%zu, z_size=%zu",
                     kf_param_x_.size(), kf_param_y_.size(), kf_param_z_.size());
        RCLCPP_ERROR(this->get_logger(), "Kalman filters will NOT be initialized - using default values");
    }

    kalman_filter_odom2map_.KalmanFilterInit(kalman_processVar2_, kalman_estimatedMeasVar2_, init_z, 1);

    {
        std::lock_guard<std::mutex> state_guard(lock_localization_state_);
        loc_initialized_ = true; /// 初始化成功
    }

    RCLCPP_INFO(this->get_logger(), "Localization initialization complete, Kalman filters ready");

    if (!enable_online_localization_)
    {
        RCLCPP_INFO(this->get_logger(),
                    "Online localization disabled; keeping initialization result and skipping continuous ICP updates");
        return;
    }

    double fitness = 0;
    auto coordinate_ori = open3d::geometry::TriangleMesh::CreateCoordinateFrame(2.0);
    auto coordinate_loc = open3d::geometry::TriangleMesh::CreateCoordinateFrame(2.0);
    auto coordinate_OBB_scan = open3d::geometry::TriangleMesh::CreateCoordinateFrame(2.0);
    std::shared_ptr<open3d::geometry::PointCloud> pcd_scan(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> pcd_scancrop(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> pcd_scan2map(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> source(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> target(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> map_coarse_crop(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> map_fine_crop(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::PointCloud> pcd_submap(new open3d::geometry::PointCloud);
    std::shared_ptr<open3d::geometry::OrientedBoundingBox> OBB_map(new open3d::geometry::OrientedBoundingBox);
    std::shared_ptr<open3d::geometry::OrientedBoundingBox> OBB_scan(new open3d::geometry::OrientedBoundingBox);
    OBB_map->color_ = Eigen::Vector3d(1, 0.5, 0);
    OBB_map->extent_ = Eigen::Vector3d(60, 60, 40);

    OBB_scan->extent_ = Eigen::Vector3d(60, 60, 40);
    OBB_scan->color_ = Eigen::Vector3d(0, 1, 0);
    rclcpp::Time time_current;
    {
        std::lock_guard<std::mutex> timestamp_guard(lock_timestamp_);
        time_current = timestamp_odom_;
    }
    rclcpp::Time time_last = time_current - rclcpp::Duration(3, 0);

    RCLCPP_INFO(this->get_logger(), "time_last: %f", time_last.seconds());
    RCLCPP_INFO(this->get_logger(), "time_current: %f", time_current.seconds());
    int scan_count = 0;

    double time_diff_loc = 5;                                     /// 前后两次定位的时间差(s)
    std::chrono::high_resolution_clock::time_point time_last_loc = std::chrono::high_resolution_clock::now(); /// 上次定位的完成时间点
    std::chrono::high_resolution_clock::time_point time_this_loc; /// 当前定位的开始时间点
    double loc_cost = 0;                                          /// 定位耗时(ms)
    while (rclcpp::ok() && !ShouldExitLocalization())
    {

        lock_timestamp_.lock();
        time_current = timestamp_odom_;
        lock_timestamp_.unlock();
        auto time_diff_frame = time_current.seconds() - time_last.seconds();
        time_last = time_current;
        if (std::fabs(time_diff_frame) < 1e-6)
        {
            loc_cost = 0.0;
            continue;
        }

        time_this_loc = std::chrono::high_resolution_clock::now();
        time_diff_loc = std::chrono::duration_cast<std::chrono::microseconds>(time_this_loc - time_last_loc).count() / 1000000.0 + loc_cost / 1000.0;

        if (time_diff_loc < loc_frequence_)
        {
            int wait_time = int((loc_frequence_ - time_diff_loc) * 1000);
            RCLCPP_DEBUG(this->get_logger(), "time_this_loc: %.3f, time_last: %.3f, time_diff: %.3f s, sleep %d ms",
                         std::chrono::duration_cast<std::chrono::milliseconds>(time_this_loc.time_since_epoch()).count() / 1000.0,
                         std::chrono::duration_cast<std::chrono::milliseconds>(time_last_loc.time_since_epoch()).count() / 1000.0,
                         time_diff_loc, wait_time);
            std::this_thread::sleep_for(std::chrono::milliseconds(wait_time));
        }
        else
        {
            RCLCPP_DEBUG(this->get_logger(), "time_diff: %.3f s, localization right now", time_diff_loc);
        }
        auto loc_s = std::chrono::high_resolution_clock::now(); /// 开始定位计时

        lock_scan_.lock();
        if (pcd_scan_cur_->IsEmpty())
        {
            lock_scan_.unlock();
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            continue;
        }
        else
        {
            Eigen::Matrix4d mat_baselink2odom_cur = Eigen::Matrix4d::Identity();
            Eigen::Matrix4d mat_baselink2map_cur = Eigen::Matrix4d::Identity();
            Eigen::Matrix4d reg_matrix = Eigen::Matrix4d::Identity();

            *pcd_scan = *pcd_scan_cur_;
            lock_scan_.unlock();

            {
                std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
                /// 是否对odom2map进行kalman滤波
                if (filter_odom2map_)
                {
                    kalman_filter_odom2map_.inputLatestNoisyMeasurement(mat_odom2map_(2, 3));
                    kalman_filter_odom2map_.inputLatestNoisyMeasurement(mat_odom2map_(2, 3)); /// 两次
                    mat_odom2map_kalman_ = mat_odom2map_;
                    mat_odom2map_kalman_(2, 3) = kalman_filter_odom2map_.getLatestEstimatedMeasurement();
                }
                mat_baselink2odom_cur = mat_baselink2odom_;
                mat_baselink2map_cur = mat_baselink2map_;
                reg_matrix = mat_odom2map_;
            }

            Eigen::Vector3d cur_loc(mat_baselink2map_cur(0, 3), mat_baselink2map_cur(1, 3), mat_baselink2map_cur(2, 3));
            auto dis_motion = ComputeMotionDis(last_loc_, cur_loc);
            bool localization_lost_lock_snapshot = false;
            int consecutive_low_fitness_snapshot = 0;
            {
                std::lock_guard<std::mutex> state_guard(lock_localization_state_);
                localization_lost_lock_snapshot = localization_lost_lock_;
                consecutive_low_fitness_snapshot = consecutive_low_fitness_count_;
            }
            if (!localization_lost_lock_snapshot && dis_motion > dis_updatemap_)
            {
                auto submap_s = std::chrono::high_resolution_clock::now();

                RCLCPP_DEBUG(this->get_logger(),
                             "last map update loc: x=%.3f, y=%.3f, z=%.3f; now loc: x=%.3f, y=%.3f, z=%.3f; distance=%.3f, updating submap",
                             last_loc_.x(), last_loc_.y(), last_loc_.z(), cur_loc.x(), cur_loc.y(), cur_loc.z(), dis_motion);
                last_loc_ = cur_loc;
                OBB_map->center_ = mat_baselink2map_cur.block<3, 1>(0, 3);
                OBB_map->R_ = mat_baselink2map_cur.block<3, 3>(0, 0);

                /// 粗地图和精地图
                *map_fine_crop = *pcd_map_fine_->Crop(*OBB_map);

                auto submap_e = std::chrono::high_resolution_clock::now();
                auto submap_cost = std::chrono::duration_cast<std::chrono::microseconds>(submap_e - submap_s).count() / 1000.0;
                RCLCPP_INFO(this->get_logger(), "submap_cost: %f ms", submap_cost);
            }

            OBB_scan->center_ = mat_baselink2odom_cur.block<3, 1>(0, 3);
            OBB_scan->R_ = mat_baselink2odom_cur.block<3, 3>(0, 0);

            auto reg0_s = std::chrono::high_resolution_clock::now();

            try
            {
                *target = *map_fine_crop;
                RCLCPP_DEBUG(this->get_logger(), "before sample, target size: %zu, has normal: %s",
                             target->points_.size(), target->HasNormals() ? "true" : "false");
                if (target->points_.size() > static_cast<size_t>(maxpoints_target_))
                {
                    target = target->RandomDownSample(double(maxpoints_target_) / target->points_.size());
                }
                RCLCPP_DEBUG(this->get_logger(), "after sample, target size: %zu, has normal: %s",
                             target->points_.size(), target->HasNormals() ? "true" : "false");

                source = pcd_scan->Crop(*OBB_scan);
                RCLCPP_DEBUG(this->get_logger(), "source size: %zu, maxpoints_source: %d",
                             source->points_.size(), maxpoints_source_);
                source = source->VoxelDownSample(voxelsize_fine_);
                RCLCPP_DEBUG(this->get_logger(), "source size after voxel downsample: %zu", source->points_.size());
                if (source->points_.size() > static_cast<size_t>(maxpoints_source_))
                {
                    source = source->RandomDownSample(double(maxpoints_source_) / source->points_.size());
                }
                RCLCPP_DEBUG(this->get_logger(), "after preprocess: %zu", source->points_.size());

                auto reg_result2 = pcd_tools::RegistrationIcp(source, target, voxelsize_fine_ * 2, reg_matrix, icp_method_);
                reg_matrix = reg_result2.transformation_ * reg_matrix;
                auto eva_result2 = open3d::pipelines::registration::EvaluateRegistration(*source, *target, voxelsize_fine_ * 4, reg_matrix);
                /// 给发布的置信度赋值
                const double loc_fitness_cur = eva_result2.fitness_;
                RCLCPP_DEBUG(this->get_logger(), "reg_result.fitness: %.3f, eva fitness: %.3f",
                             reg_result2.fitness_, eva_result2.fitness_);
                {
                    std::lock_guard<std::mutex> state_guard(lock_localization_state_);
                    loc_fitness_ = loc_fitness_cur;
                    if (loc_fitness_ < lost_lock_fitness_threshold_)
                    {
                        consecutive_low_fitness_count_ += 1;
                        if (!localization_lost_lock_ && consecutive_low_fitness_count_ >= max_consecutive_low_fitness_)
                        {
                            localization_lost_lock_ = true;
                            RCLCPP_ERROR(this->get_logger(),
                                         "Localization lost lock after %d consecutive low-fitness updates (fitness %.3f < %.3f)",
                                         consecutive_low_fitness_count_, loc_fitness_, lost_lock_fitness_threshold_);
                        }
                    }
                    else
                    {
                        consecutive_low_fitness_count_ = 0;
                    }
                    localization_lost_lock_snapshot = localization_lost_lock_;
                    consecutive_low_fitness_snapshot = consecutive_low_fitness_count_;
                }

                if (localization_lost_lock_snapshot)
                {
                    auto loc_e = std::chrono::high_resolution_clock::now(); /// 结束定位计时
                    time_last_loc = loc_e;
                    loc_cost = std::chrono::duration_cast<std::chrono::microseconds>(loc_e - loc_s).count() / 1000.0;
                    RCLCPP_WARN(this->get_logger(),
                                "Localization is in lost-lock protection, skipping online update (consecutive_low_fitness=%d)",
                                consecutive_low_fitness_snapshot);
                    RCLCPP_INFO_THROTTLE(this->get_logger(), *this->get_clock(), 5000,
                                         "localization cost: %f ms", loc_cost);
                    continue;
                }

                /// 超过阈值才更新,防止因配准结果有问题而导致定位出问题
                if (loc_fitness_cur > threshold_fitness_)
                {
                    bool accepted_update = false;
                    {
                        std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
                        if (open3d_loc::ShouldAcceptLocalizationUpdate(
                                mat_odom2map_, reg_matrix,
                                max_online_translation_jump_m_,
                                max_online_yaw_jump_deg_ * PI / 180.0))
                        {
                            mat_odom2map_ = reg_matrix;
                            accepted_update = true;
                        }
                        else
                        {
                            RCLCPP_WARN(this->get_logger(),
                                        "Rejecting online localization jump despite fitness %.3f: exceeds %.2fm / %.2fdeg guard",
                                        loc_fitness_cur, max_online_translation_jump_m_, max_online_yaw_jump_deg_);
                        }
                    }
                    if (accepted_update)
                    {
                        std::lock_guard<std::mutex> state_guard(lock_localization_state_);
                        localization_lost_lock_ = false;
                        consecutive_low_fitness_count_ = 0;
                    }
                }
            }
            catch (const std::exception& e)
            {
                RCLCPP_ERROR(this->get_logger(), "Localization ICP failed: %s; entering lost-lock protection", e.what());
                {
                    std::lock_guard<std::mutex> state_guard(lock_localization_state_);
                    localization_lost_lock_ = true;
                    consecutive_low_fitness_count_ = 0;
                }
                auto loc_e = std::chrono::high_resolution_clock::now();
                time_last_loc = loc_e;
                loc_cost = std::chrono::duration_cast<std::chrono::microseconds>(loc_e - loc_s).count() / 1000.0;
                RCLCPP_INFO_THROTTLE(this->get_logger(), *this->get_clock(), 5000,
                                     "localization cost: %f ms (after ICP exception)", loc_cost);
                continue;
            }

            // save_path
            if (save_scan_)
            {
                pcd_scan->Transform(mat_baselink2odom_cur.inverse());
                pcd_scan2map->Transform(mat_baselink2map_cur.inverse());
                open3d::io::WritePointCloud(save_scan_path_ + std::to_string(scan_count) + "_ori.ply", *pcd_scan);
                open3d::io::WritePointCloud(save_scan_path_ + std::to_string(scan_count) + "_crop.ply", *pcd_scan2map);
                scan_count += 1;
            }

            auto loc_e = std::chrono::high_resolution_clock::now(); /// 结束定位计时
            time_last_loc = loc_e;
            loc_cost = std::chrono::duration_cast<std::chrono::microseconds>(loc_e - loc_s).count() / 1000.0;
            RCLCPP_INFO_THROTTLE(this->get_logger(), *this->get_clock(), 5000,
                                 "localization cost: %f ms", loc_cost);
        }
    }
}

void GloabalLocalization::StartLoc()
{
    thread_loc_ = std::thread(&GloabalLocalization::Localization, this);
}

bool GloabalLocalization::ShouldExitLocalization()
{
    std::lock_guard<std::mutex> guard(lock_exit_);
    return flag_exit_;
}

void GloabalLocalization::CallbackInitialPose(const geometry_msgs::msg::PoseWithCovarianceStamped::SharedPtr initialpose)
{
    Eigen::Matrix4d odom2map_before = Eigen::Matrix4d::Identity();
    Eigen::Matrix4d odom2map_after = Eigen::Matrix4d::Identity();
    bool loc_initialized_snapshot = false;
    double loc_fitness_snapshot = 0.0;
    {
        std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
        odom2map_before = mat_odom2map_;
    }
    {
        std::lock_guard<std::mutex> state_guard(lock_localization_state_);
        loc_initialized_snapshot = loc_initialized_;
        loc_fitness_snapshot = loc_fitness_;
    }
    std::cout << "mat_odom2map_\n"
              << odom2map_before << std::endl;
    std::cout << "confidence_loc_th_: " << confidence_loc_th_ << " current confidence: " << loc_fitness_snapshot << std::endl;

    if (!(loc_initialized_snapshot && loc_fitness_snapshot > 0.99))
    {
        std::cout << "initpose:x y z, x y z w\n"
                  << initialpose->pose.pose.position.x << " "
                  << initialpose->pose.pose.position.y << " "
                  << initialpose->pose.pose.position.z << " "
                  << initialpose->pose.pose.orientation.x << " "
                  << initialpose->pose.pose.orientation.y << " "
                  << initialpose->pose.pose.orientation.z << " "
                  << initialpose->pose.pose.orientation.w << std::endl;

        Eigen::Matrix4d initialpose_matrix = Eigen::Matrix4d::Identity();
        Eigen::Quaterniond rotation_q;
        rotation_q.w() = initialpose->pose.pose.orientation.w;
        rotation_q.x() = initialpose->pose.pose.orientation.x;
        rotation_q.y() = initialpose->pose.pose.orientation.y;
        rotation_q.z() = initialpose->pose.pose.orientation.z;
        initialpose_matrix.block<3, 3>(0, 0) = rotation_q.matrix();
        initialpose_matrix.block<3, 1>(0, 3) = Eigen::Vector3d(initialpose->pose.pose.position.x, initialpose->pose.pose.position.y, initialpose->pose.pose.position.z);
        {
            std::lock_guard<std::mutex> pose_guard(lock_mat_odom2map_);
            mat_initialpose_ = initialpose_matrix;
            mat_odom2map_ = initialpose_matrix;
            odom2map_after = mat_odom2map_;
        }
        {
            std::lock_guard<std::mutex> state_guard(lock_localization_state_);
            localization_lost_lock_ = false;
            consecutive_low_fitness_count_ = 0;
        }
        RCLCPP_WARN(this->get_logger(), "Manual initial pose received, clearing lost-lock protection state");
        std::cout << "\n\n*** update mat_odom2map_" << std::endl;
    }
    else
    {
        odom2map_after = odom2map_before;
    }
    std::cout << "mat_odom2map_\n"
              << odom2map_after << std::endl;
}

double GloabalLocalization::ComputeMotionDis(const Eigen::Vector3d &a, const Eigen::Vector3d &b)
{
    return std::sqrt(std::pow(a.x() - b.x(), 2) + std::pow(a.y() - b.y(), 2) + std::pow(a.z() - b.z(), 2));
}

int main(int argc, char *argv[])
{
    rclcpp::init(argc, argv);
    auto node = std::make_shared<GloabalLocalization>();

    // 使用多线程执行器，可以指定线程数
    rclcpp::executors::MultiThreadedExecutor executor(rclcpp::ExecutorOptions(), 4);
    executor.add_node(node);
    executor.spin();

    rclcpp::shutdown();
    return 0;
}
