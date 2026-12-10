// This is an advanced implementation of the algorithm described in the
// following paper:
//   J. Zhang and S. Singh. LOAM: Lidar Odometry and Mapping in Real-time.
//     Robotics: Science and Systems Conference (RSS). Berkeley, CA, July 2014.

// Modifier: Livox               dev@livoxtech.com

// Copyright 2013, Ji Zhang, Carnegie Mellon University
// Further contributions copyright (c) 2016, Southwest Research Institute
// All rights reserved.
//
// Redistribution and use in source and binary forms, with or without
// modification, are permitted provided that the following conditions are met:
//
// 1. Redistributions of source code must retain the above copyright notice,
//    this list of conditions and the following disclaimer.
// 2. Redistributions in binary form must reproduce the above copyright notice,
//    this list of conditions and the following disclaimer in the documentation
//    and/or other materials provided with the distribution.
// 3. Neither the name of the copyright holder nor the names of its
//    contributors may be used to endorse or promote products derived from this
//    software without specific prior written permission.
//
// THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
// AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
// IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
// ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
// LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
// CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
// SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
// INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
// CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
// ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
// POSSIBILITY OF SUCH DAMAGE.
#include <omp.h>
#include <mutex>
#include <math.h>
#include <thread>
#include <fstream>
#include <filesystem>
#include <csignal>
#include <chrono>
#include <atomic>
#include <sstream>
#include <unistd.h>
#include <so3_math.h>
#include <rclcpp/rclcpp.hpp>
#include <Eigen/Core>
#include <Eigen/Geometry>
#include "IMU_Processing.hpp"
#include <diagnostic_msgs/msg/diagnostic_array.hpp>
#include <diagnostic_msgs/msg/diagnostic_status.hpp>
#include <diagnostic_msgs/msg/key_value.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <nav_msgs/msg/path.hpp>
#include <visualization_msgs/msg/marker.hpp>
#include <pcl_conversions/pcl_conversions.h>
#include <pcl/point_cloud.h>
#include <pcl/point_types.h>
#include <pcl/filters/voxel_grid.h>
#include <pcl/io/pcd_io.h>
#include <sensor_msgs/msg/point_cloud2.hpp>
#include <sensor_msgs/msg/imu.hpp>
#include <std_srvs/srv/trigger.hpp>
#include <tf2_ros/transform_broadcaster.h>
#include <geometry_msgs/msg/transform_stamped.hpp>
#include <geometry_msgs/msg/vector3.hpp>
#include <livox_ros_driver2/msg/custom_msg.hpp>
// #include <livox_interfaces/msg/custom_msg.hpp>
#include "fast_lio/frame_conventions.hpp"
#include "preprocess.h"
#include <ikd-Tree/ikd_Tree.h>

#define INIT_TIME (0.1)
#define LASER_POINT_COV (0.001)
#define MAXN (720000)
#define PUBFRAME_PERIOD (20)

/*** Time Log Variables ***/
double kdtree_incremental_time = 0.0, kdtree_search_time = 0.0, kdtree_delete_time = 0.0;
double match_time = 0, solve_time = 0, solve_const_H_time = 0;
int kdtree_size_st = 0, kdtree_size_end = 0, add_point_size = 0, kdtree_delete_counter = 0;
bool runtime_pos_log = false, pcd_save_en = false, time_sync_en = false, extrinsic_est_en = true, path_en = true;
struct FastLioTimeLogEntry
{
    double timestamp;
    double total_time;
    int scan_point_size;
    double incremental_time;
    double search_time;
    int delete_size;
    double delete_time;
    int tree_size_start;
    int tree_size_end;
    double average_total_time;
    int add_point_size;
    double preprocess_time;
};
vector<FastLioTimeLogEntry> time_log_entries;
std::atomic<double> last_preprocess_time{0.0};
/**************************/

vector<float> res_last;
float DET_RANGE = 300.0f;
const float MOV_THRESHOLD = 1.5f;
double time_diff_lidar_to_imu = 0.0;
size_t max_lidar_buffer_size = 10;
size_t max_imu_buffer_size = 1000;
double max_imu_lag_before_drop_sec = 0.2;
bool drop_stale_lidar_enable = true;
bool sync_diagnostics_enable = true;
double sync_diagnostics_frequency = 1.0;
std::atomic<size_t> total_dropped_lidar_frames{0};
std::atomic<size_t> total_trimmed_lidar_frames{0};
std::atomic<size_t> total_trimmed_imu_msgs{0};
std::atomic<size_t> last_dropped_lidar_frames{0};
std::atomic<double> last_imu_lag_to_lidar_end_sec{0.0};

mutex mtx_buffer;
condition_variable sig_buffer;

string root_dir = ROOT_DIR;
string map_file_path, lid_topic, imu_topic;
string odom_frame = fast_lio::kWorldFrame;
string body_frame = fast_lio::kBodyFrame;
string base_frame = fast_lio::kBaseFrame;
vector<double> body_to_base_xyz(3, 0.0);
vector<double> body_to_base_rpy(3, 0.0);
Eigen::Matrix4d body_to_base = Eigen::Matrix4d::Identity();

namespace {
constexpr double kSyncWarnThresholdSec = 0.02;
constexpr double kSelfSyncTriggerThresholdSec = 0.1;
constexpr double kMaxForwardTimeJumpSec = 10.0;

const rclcpp::Logger &SyncLogger()
{
    static const rclcpp::Logger logger = rclcpp::get_logger("laser_mapping_sync");
    return logger;
}

bool ShouldEmitSyncWarning(double current_time)
{
    static double last_warn_time = -1.0;
    if (last_warn_time < 0.0 || current_time - last_warn_time >= 5.0)
    {
        last_warn_time = current_time;
        return true;
    }
    return false;
}

double EstimateLivoxFrameDurationSec(const livox_ros_driver2::msg::CustomMsg &msg)
{
    uint32_t max_offset_time = 0;
    for (const auto &point : msg.points)
    {
        if (point.offset_time > max_offset_time)
        {
            max_offset_time = point.offset_time;
        }
    }
    return static_cast<double>(max_offset_time) * 1e-9;
}

void EnsureFastLioOutputDirs(const std::string &root_dir_path)
{
    std::error_code ec;
    std::filesystem::create_directories(root_dir_path + "/Log", ec);
    if (ec) {
        std::cerr << "Failed to create FAST_LIO Log directory at "
                  << root_dir_path << "/Log: " << ec.message() << std::endl;
    }

    ec.clear();
    std::filesystem::create_directories(root_dir_path + "/PCD", ec);
    if (ec) {
        std::cerr << "Failed to create FAST_LIO PCD directory at "
                  << root_dir_path << "/PCD: " << ec.message() << std::endl;
    }
}
}  // namespace

double res_mean_last = 0.05, total_residual = 0.0;
double last_timestamp_lidar = 0, last_timestamp_imu = -1.0;
double gyr_cov = 0.1, acc_cov = 0.1, b_gyr_cov = 0.0001, b_acc_cov = 0.0001;
double filter_size_corner_min = 0, filter_size_surf_min = 0, filter_size_map_min = 0, fov_deg = 0;
double cube_len = 0, HALF_FOV_COS = 0, FOV_DEG = 0, total_distance = 0, lidar_end_time = 0, first_lidar_time = 0.0;
int effct_feat_num = 0, time_log_counter = 0, scan_count = 0;
std::atomic<int> publish_count{0};
int iterCount = 0, feats_down_size = 0, NUM_MAX_ITERATIONS = 0, laserCloudValidNum = 0, pcd_save_interval = -1, pcd_index = 0;
vector<char> point_selected_surf;
bool lidar_pushed, flg_first_scan = true, flg_exit = false, flg_EKF_inited;
bool scan_pub_en = false, dense_pub_en = false, scan_body_pub_en = false, scan_base_pub_en = false;
bool is_first_lidar = true;

vector<vector<int>> pointSearchInd_surf;
vector<BoxPointType> cub_needrm;
vector<PointVector> Nearest_Points;
vector<double> extrinT(3, 0.0);
vector<double> extrinR(9, 0.0);
deque<double> time_buffer;
deque<PointCloudXYZI::Ptr> lidar_buffer;
deque<sensor_msgs::msg::Imu::ConstSharedPtr> imu_buffer;
extern double lidar_mean_scantime;

void TrimFastLioSensorBuffers(const char *source)
{
    size_t dropped_lidar = 0;
    size_t dropped_imu = 0;

    while (lidar_buffer.size() > max_lidar_buffer_size)
    {
        lidar_buffer.pop_front();
        if (!time_buffer.empty())
        {
            time_buffer.pop_front();
        }
        dropped_lidar++;
        lidar_pushed = false;
    }

    while (time_buffer.size() > lidar_buffer.size())
    {
        time_buffer.pop_front();
    }

    while (imu_buffer.size() > max_imu_buffer_size)
    {
        imu_buffer.pop_front();
        dropped_imu++;
    }

    if (dropped_lidar > 0 || dropped_imu > 0)
    {
        total_trimmed_lidar_frames.fetch_add(dropped_lidar, std::memory_order_relaxed);
        total_trimmed_imu_msgs.fetch_add(dropped_imu, std::memory_order_relaxed);
    }

    if ((dropped_lidar > 0 || dropped_imu > 0) && ShouldEmitSyncWarning(last_timestamp_lidar))
    {
        RCLCPP_WARN(
            SyncLogger(),
            "Trimmed FAST_LIO sensor buffers from %s (dropped_lidar=%zu, dropped_imu=%zu, lidar_buffer=%zu, imu_buffer=%zu).",
            source,
            dropped_lidar,
            dropped_imu,
            lidar_buffer.size(),
            imu_buffer.size());
    }
}

double EstimateBufferedLidarEndTime()
{
    if (lidar_buffer.empty() || time_buffer.empty())
    {
        return lidar_end_time;
    }

    const auto &lidar = lidar_buffer.front();
    const double lidar_begin_time = time_buffer.front();
    if (lidar->points.size() <= 1)
    {
        return lidar_begin_time + lidar_mean_scantime;
    }

    const double frame_duration = lidar->points.back().curvature / double(1000);
    if (frame_duration < 0.5 * lidar_mean_scantime)
    {
        return lidar_begin_time + lidar_mean_scantime;
    }

    return lidar_begin_time + frame_duration;
}

void PopFrontLidarFrame()
{
    if (!lidar_buffer.empty())
    {
        lidar_buffer.pop_front();
    }
    if (!time_buffer.empty())
    {
        time_buffer.pop_front();
    }
    lidar_pushed = false;
}

bool DropStaleLidarFramesWaitingForImu(double imu_lag_to_lidar_end)
{
    if (imu_lag_to_lidar_end <= max_imu_lag_before_drop_sec)
    {
        return false;
    }

    size_t dropped_lidar_frames = 0;
    last_imu_lag_to_lidar_end_sec.store(imu_lag_to_lidar_end, std::memory_order_relaxed);
    while (lidar_buffer.size() > 1 && imu_lag_to_lidar_end > max_imu_lag_before_drop_sec)
    {
        PopFrontLidarFrame();
        dropped_lidar_frames++;
        imu_lag_to_lidar_end = EstimateBufferedLidarEndTime() - last_timestamp_imu;
        last_imu_lag_to_lidar_end_sec.store(imu_lag_to_lidar_end, std::memory_order_relaxed);
    }

    if (!lidar_buffer.empty() && imu_lag_to_lidar_end > max_imu_lag_before_drop_sec)
    {
        PopFrontLidarFrame();
        dropped_lidar_frames++;
    }

    if (dropped_lidar_frames > 0)
    {
        total_dropped_lidar_frames.fetch_add(dropped_lidar_frames, std::memory_order_relaxed);
        last_dropped_lidar_frames.store(dropped_lidar_frames, std::memory_order_relaxed);
    }

    if (dropped_lidar_frames > 0 && ShouldEmitSyncWarning(last_timestamp_lidar))
    {
        RCLCPP_WARN(
            SyncLogger(),
            "Dropped stale LiDAR frames instead of waiting indefinitely for IMU coverage "
            "(dropped=%zu, lag_to_lidar_end=%.6f s, max_allowed=%.6f s, imu=%.6f, lidar_end=%.6f, lidar_buffer=%zu, imu_buffer=%zu).",
            dropped_lidar_frames,
            imu_lag_to_lidar_end,
            max_imu_lag_before_drop_sec,
            last_timestamp_imu,
            lidar_end_time,
            lidar_buffer.size(),
            imu_buffer.size());
    }

    return true;
}

PointCloudXYZI::Ptr featsFromMap(new PointCloudXYZI());
PointCloudXYZI::Ptr feats_undistort(new PointCloudXYZI());
PointCloudXYZI::Ptr feats_down_body(new PointCloudXYZI());
PointCloudXYZI::Ptr feats_down_world(new PointCloudXYZI());
PointCloudXYZI::Ptr normvec(new PointCloudXYZI(100000, 1));
PointCloudXYZI::Ptr laserCloudOri(new PointCloudXYZI(100000, 1));
PointCloudXYZI::Ptr corr_normvect(new PointCloudXYZI(100000, 1));
PointCloudXYZI::Ptr _featsArray;

pcl::VoxelGrid<PointType> downSizeFilterSurf;
pcl::VoxelGrid<PointType> downSizeFilterMap;

KD_TREE<PointType> ikdtree;

V3F XAxisPoint_body(LIDAR_SP_LEN, 0.0, 0.0);
V3F XAxisPoint_world(LIDAR_SP_LEN, 0.0, 0.0);
V3D euler_cur;
V3D position_last(Zero3d);
V3D Lidar_T_wrt_IMU(Zero3d);
M3D Lidar_R_wrt_IMU(Eye3d);

/*** EKF inputs and output ***/
MeasureGroup Measures;
esekfom::esekf<state_ikfom, 12, input_ikfom> kf;
state_ikfom state_point;
vect3 pos_lid;

nav_msgs::msg::Path path;
nav_msgs::msg::Odometry odomAftMapped;
geometry_msgs::msg::Quaternion geoQuat;
geometry_msgs::msg::PoseStamped msg_body_pose;

shared_ptr<Preprocess> p_pre(new Preprocess());
shared_ptr<ImuProcess> p_imu(new ImuProcess());

void SigHandle(int sig)
{
    flg_exit = true;
    std::cout << "catch sig %d" << sig << std::endl;
    sig_buffer.notify_all();
    rclcpp::shutdown();
}

inline void dump_lio_state_to_log(FILE *fp)
{
    if (fp == nullptr)
    {
        return;
    }
    V3D rot_ang(Log(state_point.rot.toRotationMatrix()));
    fprintf(fp, "%lf ", Measures.lidar_beg_time - first_lidar_time);
    fprintf(fp, "%lf %lf %lf ", rot_ang(0), rot_ang(1), rot_ang(2));                            // Angle
    fprintf(fp, "%lf %lf %lf ", state_point.pos(0), state_point.pos(1), state_point.pos(2));    // Pos
    fprintf(fp, "%lf %lf %lf ", 0.0, 0.0, 0.0);                                                 // omega
    fprintf(fp, "%lf %lf %lf ", state_point.vel(0), state_point.vel(1), state_point.vel(2));    // Vel
    fprintf(fp, "%lf %lf %lf ", 0.0, 0.0, 0.0);                                                 // Acc
    fprintf(fp, "%lf %lf %lf ", state_point.bg(0), state_point.bg(1), state_point.bg(2));       // Bias_g
    fprintf(fp, "%lf %lf %lf ", state_point.ba(0), state_point.ba(1), state_point.ba(2));       // Bias_a
    fprintf(fp, "%lf %lf %lf ", state_point.grav[0], state_point.grav[1], state_point.grav[2]); // Bias_a
    fprintf(fp, "\r\n");
    fflush(fp);
}

void pointBodyToWorld_ikfom(PointType const *const pi, PointType *const po, state_ikfom &s)
{
    V3D p_body(pi->x, pi->y, pi->z);
    V3D p_global(s.rot * (s.offset_R_L_I * p_body + s.offset_T_L_I) + s.pos);

    po->x = p_global(0);
    po->y = p_global(1);
    po->z = p_global(2);
    po->intensity = pi->intensity;
}

void pointBodyToWorld(PointType const *const pi, PointType *const po)
{
    V3D p_body(pi->x, pi->y, pi->z);
    V3D p_global(state_point.rot * (state_point.offset_R_L_I * p_body + state_point.offset_T_L_I) + state_point.pos);

    po->x = p_global(0);
    po->y = p_global(1);
    po->z = p_global(2);
    po->intensity = pi->intensity;
}

template <typename T>
void pointBodyToWorld(const Matrix<T, 3, 1> &pi, Matrix<T, 3, 1> &po)
{
    V3D p_body(pi[0], pi[1], pi[2]);
    V3D p_global(state_point.rot * (state_point.offset_R_L_I * p_body + state_point.offset_T_L_I) + state_point.pos);

    po[0] = p_global(0);
    po[1] = p_global(1);
    po[2] = p_global(2);
}

void RGBpointBodyToWorld(PointType const *const pi, PointType *const po)
{
    V3D p_body(pi->x, pi->y, pi->z);
    V3D p_global(state_point.rot * (state_point.offset_R_L_I * p_body + state_point.offset_T_L_I) + state_point.pos);

    po->x = p_global(0);
    po->y = p_global(1);
    po->z = p_global(2);
    po->intensity = pi->intensity;
}

void RGBpointBodyLidarToIMU(PointType const *const pi, PointType *const po)
{
    V3D p_body_lidar(pi->x, pi->y, pi->z);
    V3D p_body_imu(state_point.offset_R_L_I * p_body_lidar + state_point.offset_T_L_I);

    po->x = p_body_imu(0);
    po->y = p_body_imu(1);
    po->z = p_body_imu(2);
    po->intensity = pi->intensity;
}

void points_cache_collect()
{
    PointVector points_history;
    ikdtree.acquire_removed_points(points_history);
    // for (int i = 0; i < points_history.size(); i++) _featsArray->push_back(points_history[i]);
}

BoxPointType LocalMap_Points;
bool Localmap_Initialized = false;
void lasermap_fov_segment()
{
    cub_needrm.clear();
    kdtree_delete_counter = 0;
    kdtree_delete_time = 0.0;
    pointBodyToWorld(XAxisPoint_body, XAxisPoint_world);
    V3D pos_LiD = pos_lid;
    if (!Localmap_Initialized)
    {
        for (int i = 0; i < 3; i++)
        {
            LocalMap_Points.vertex_min[i] = pos_LiD(i) - cube_len / 2.0;
            LocalMap_Points.vertex_max[i] = pos_LiD(i) + cube_len / 2.0;
        }
        Localmap_Initialized = true;
        return;
    }
    float dist_to_map_edge[3][2];
    bool need_move = false;
    for (int i = 0; i < 3; i++)
    {
        dist_to_map_edge[i][0] = fabs(pos_LiD(i) - LocalMap_Points.vertex_min[i]);
        dist_to_map_edge[i][1] = fabs(pos_LiD(i) - LocalMap_Points.vertex_max[i]);
        if (dist_to_map_edge[i][0] <= MOV_THRESHOLD * DET_RANGE || dist_to_map_edge[i][1] <= MOV_THRESHOLD * DET_RANGE)
            need_move = true;
    }
    if (!need_move)
        return;
    BoxPointType New_LocalMap_Points, tmp_boxpoints;
    New_LocalMap_Points = LocalMap_Points;
    float mov_dist = max((cube_len - 2.0 * MOV_THRESHOLD * DET_RANGE) * 0.5 * 0.9, double(DET_RANGE * (MOV_THRESHOLD - 1)));
    for (int i = 0; i < 3; i++)
    {
        tmp_boxpoints = LocalMap_Points;
        if (dist_to_map_edge[i][0] <= MOV_THRESHOLD * DET_RANGE)
        {
            New_LocalMap_Points.vertex_max[i] -= mov_dist;
            New_LocalMap_Points.vertex_min[i] -= mov_dist;
            tmp_boxpoints.vertex_min[i] = LocalMap_Points.vertex_max[i] - mov_dist;
            cub_needrm.push_back(tmp_boxpoints);
        }
        else if (dist_to_map_edge[i][1] <= MOV_THRESHOLD * DET_RANGE)
        {
            New_LocalMap_Points.vertex_max[i] += mov_dist;
            New_LocalMap_Points.vertex_min[i] += mov_dist;
            tmp_boxpoints.vertex_max[i] = LocalMap_Points.vertex_min[i] + mov_dist;
            cub_needrm.push_back(tmp_boxpoints);
        }
    }
    LocalMap_Points = New_LocalMap_Points;

    points_cache_collect();
    double delete_begin = omp_get_wtime();
    if (cub_needrm.size() > 0)
        kdtree_delete_counter = ikdtree.Delete_Point_Boxes(cub_needrm);
    kdtree_delete_time = omp_get_wtime() - delete_begin;
}

double timediff_lidar_wrt_imu = 0.0;
bool timediff_set_flg = false;

void standard_pcl_cbk(const sensor_msgs::msg::PointCloud2::UniquePtr msg)
{
    mtx_buffer.lock();
    scan_count++;
    double cur_time = get_time_sec(msg->header.stamp);
    double preprocess_start_time = omp_get_wtime();
    if (!is_first_lidar && cur_time < last_timestamp_lidar)
    {
        std::cerr << "lidar loop back, clear buffer" << std::endl;
        lidar_buffer.clear();
        time_buffer.clear();
        lidar_pushed = false;
    }
    else if (!is_first_lidar && cur_time - last_timestamp_lidar > kMaxForwardTimeJumpSec)
    {
        RCLCPP_ERROR(SyncLogger(),
            "Large forward time jump (%.3f s) in LiDAR stream, shutting down.",
            cur_time - last_timestamp_lidar);
        mtx_buffer.unlock();
        exit(1);
    }
    if (is_first_lidar)
    {
        is_first_lidar = false;
    }

    PointCloudXYZI::Ptr ptr(new PointCloudXYZI());
    p_pre->process(msg, ptr);
    lidar_buffer.push_back(ptr);
    time_buffer.push_back(cur_time);
    last_timestamp_lidar = cur_time;
    TrimFastLioSensorBuffers("lidar callback");
    if (runtime_pos_log)
        last_preprocess_time.store(omp_get_wtime() - preprocess_start_time, std::memory_order_relaxed);
    mtx_buffer.unlock();
    sig_buffer.notify_all();
}

void livox_pcl_cbk(const livox_ros_driver2::msg::CustomMsg::UniquePtr msg)
// void livox_pcl_cbk(const livox_interfaces::msg::CustomMsg::UniquePtr msg)
{
    mtx_buffer.lock();
    double cur_time = get_time_sec(msg->header.stamp);
    double preprocess_start_time = omp_get_wtime();
    scan_count++;
    if (!is_first_lidar && cur_time < last_timestamp_lidar)
    {
        std::cerr << "lidar loop back, clear buffer" << std::endl;
        lidar_buffer.clear();
        time_buffer.clear();
        lidar_pushed = false;
    }
    else if (!is_first_lidar && cur_time - last_timestamp_lidar > kMaxForwardTimeJumpSec)
    {
        RCLCPP_ERROR(SyncLogger(),
            "Large forward time jump (%.3f s) in LiDAR stream, shutting down.",
            cur_time - last_timestamp_lidar);
        mtx_buffer.unlock();
        exit(1);
    }
    if (is_first_lidar)
    {
        is_first_lidar = false;
    }
    last_timestamp_lidar = cur_time;

    const double lidar_frame_duration_for_warn = EstimateLivoxFrameDurationSec(*msg);
    const double lidar_end_time_for_warn = last_timestamp_lidar + lidar_frame_duration_for_warn;
    const double imu_lag_to_lidar_end = lidar_end_time_for_warn - last_timestamp_imu;
    if (!time_sync_en && imu_lag_to_lidar_end > kSyncWarnThresholdSec && !imu_buffer.empty())
    {
        if (ShouldEmitSyncWarning(cur_time))
        {
            RCLCPP_WARN(
                SyncLogger(),
                "LiDAR frame is not yet covered by IMU data while time_sync_en is disabled "
                "(lag_to_lidar_end=%.6f s, imu=%.6f, lidar_begin=%.6f, lidar_end=%.6f, frame_duration=%.6f).",
                imu_lag_to_lidar_end,
                last_timestamp_imu,
                last_timestamp_lidar,
                lidar_end_time_for_warn,
                lidar_frame_duration_for_warn);
        }
    }

    if (time_sync_en && !timediff_set_flg && abs(last_timestamp_lidar - last_timestamp_imu) > kSelfSyncTriggerThresholdSec && !imu_buffer.empty())
    {
        timediff_set_flg = true;
        timediff_lidar_wrt_imu = last_timestamp_lidar + 0.1 - last_timestamp_imu;
        RCLCPP_WARN(
            SyncLogger(),
            "Self sync IMU and LiDAR, inferred time diff is %.10f s.",
            timediff_lidar_wrt_imu);
    }

    PointCloudXYZI::Ptr ptr(new PointCloudXYZI());
    p_pre->process(msg, ptr);
    lidar_buffer.push_back(ptr);
    time_buffer.push_back(last_timestamp_lidar);
    TrimFastLioSensorBuffers("lidar callback");

    if (runtime_pos_log)
        last_preprocess_time.store(omp_get_wtime() - preprocess_start_time, std::memory_order_relaxed);
    mtx_buffer.unlock();
    sig_buffer.notify_all();
}

void imu_cbk(const sensor_msgs::msg::Imu::UniquePtr msg_in)
{
    publish_count.fetch_add(1, std::memory_order_relaxed);
    // cout<<"IMU got at: "<<msg_in->header.stamp.toSec()<<endl;
    sensor_msgs::msg::Imu::SharedPtr msg(new sensor_msgs::msg::Imu(*msg_in));

    msg->header.stamp = get_ros_time(get_time_sec(msg_in->header.stamp) - time_diff_lidar_to_imu);
    {
        std::lock_guard<std::mutex> lock(mtx_buffer);

        if (abs(timediff_lidar_wrt_imu) > 0.1 && time_sync_en)
        {
            msg->header.stamp =
                rclcpp::Time(timediff_lidar_wrt_imu + get_time_sec(msg_in->header.stamp));
        }

        double timestamp = get_time_sec(msg->header.stamp);
        if (timestamp < last_timestamp_imu)
        {
            std::cerr << "lidar loop back, clear buffer" << std::endl;
            imu_buffer.clear();
        }
        else if (last_timestamp_imu > 0 && timestamp - last_timestamp_imu > kMaxForwardTimeJumpSec)
        {
            RCLCPP_ERROR(SyncLogger(),
                "Large forward time jump (%.3f s) in IMU stream, shutting down.",
                timestamp - last_timestamp_imu);
            exit(1);
        }

        last_timestamp_imu = timestamp;

        imu_buffer.push_back(msg);
        TrimFastLioSensorBuffers("imu callback");
    }
    sig_buffer.notify_all();
}

double lidar_mean_scantime = 0.0;
int scan_num = 0;
bool sync_packages(MeasureGroup &meas)
{
    std::lock_guard<std::mutex> lock(mtx_buffer);

    if (lidar_buffer.empty() || imu_buffer.empty())
    {
        return false;
    }

    /*** push a lidar scan ***/
    if (!lidar_pushed)
    {
        meas.lidar = lidar_buffer.front();
        meas.lidar_beg_time = time_buffer.front();
        if (meas.lidar->points.size() <= 1) // time too little
        {
            lidar_end_time = meas.lidar_beg_time + lidar_mean_scantime;
            std::cerr << "Too few input point cloud!\n";
        }
        else if (meas.lidar->points.back().curvature / double(1000) < 0.5 * lidar_mean_scantime)
        {
            lidar_end_time = meas.lidar_beg_time + lidar_mean_scantime;
        }
        else
        {
            scan_num++;
            lidar_end_time = meas.lidar_beg_time + meas.lidar->points.back().curvature / double(1000);
            lidar_mean_scantime += (meas.lidar->points.back().curvature / double(1000) - lidar_mean_scantime) / scan_num;
        }

        meas.lidar_end_time = lidar_end_time;

        lidar_pushed = true;
    }

    if (last_timestamp_imu < lidar_end_time)
    {
        const double imu_lag_to_lidar_end = lidar_end_time - last_timestamp_imu;
        last_imu_lag_to_lidar_end_sec.store(imu_lag_to_lidar_end, std::memory_order_relaxed);
        if (drop_stale_lidar_enable)
        {
            DropStaleLidarFramesWaitingForImu(imu_lag_to_lidar_end);
        }
        return false;
    }
    last_imu_lag_to_lidar_end_sec.store(lidar_end_time - last_timestamp_imu, std::memory_order_relaxed);

    /*** push imu data, and pop from imu buffer ***/
    double imu_time = get_time_sec(imu_buffer.front()->header.stamp);
    meas.imu.clear();
    while ((!imu_buffer.empty()) && (imu_time < lidar_end_time))
    {
        imu_time = get_time_sec(imu_buffer.front()->header.stamp);
        if (imu_time > lidar_end_time)
            break;
        meas.imu.push_back(imu_buffer.front());
        imu_buffer.pop_front();
    }

    lidar_buffer.pop_front();
    time_buffer.pop_front();
    lidar_pushed = false;
    return true;
}

int process_increments = 0;
void map_incremental()
{
    PointVector PointToAdd;
    PointVector PointNoNeedDownsample;
    PointToAdd.reserve(feats_down_size);
    PointNoNeedDownsample.reserve(feats_down_size);
    for (int i = 0; i < feats_down_size; i++)
    {
        /* transform to world frame */
        pointBodyToWorld(&(feats_down_body->points[i]), &(feats_down_world->points[i]));
        /* decide if need add to map */
        if (!Nearest_Points[i].empty() && flg_EKF_inited)
        {
            const PointVector &points_near = Nearest_Points[i];
            bool need_add = true;
            BoxPointType Box_of_Point;
            PointType downsample_result, mid_point;
            mid_point.x = floor(feats_down_world->points[i].x / filter_size_map_min) * filter_size_map_min + 0.5 * filter_size_map_min;
            mid_point.y = floor(feats_down_world->points[i].y / filter_size_map_min) * filter_size_map_min + 0.5 * filter_size_map_min;
            mid_point.z = floor(feats_down_world->points[i].z / filter_size_map_min) * filter_size_map_min + 0.5 * filter_size_map_min;
            float dist = calc_dist(feats_down_world->points[i], mid_point);
            if (fabs(points_near[0].x - mid_point.x) > 0.5 * filter_size_map_min && fabs(points_near[0].y - mid_point.y) > 0.5 * filter_size_map_min && fabs(points_near[0].z - mid_point.z) > 0.5 * filter_size_map_min)
            {
                PointNoNeedDownsample.push_back(feats_down_world->points[i]);
                continue;
            }
            for (int readd_i = 0; readd_i < NUM_MATCH_POINTS; readd_i++)
            {
                if (points_near.size() < NUM_MATCH_POINTS)
                    break;
                if (calc_dist(points_near[readd_i], mid_point) < dist)
                {
                    need_add = false;
                    break;
                }
            }
            if (need_add)
                PointToAdd.push_back(feats_down_world->points[i]);
        }
        else
        {
            PointToAdd.push_back(feats_down_world->points[i]);
        }
    }

    double st_time = omp_get_wtime();
    add_point_size = ikdtree.Add_Points(PointToAdd, true);
    ikdtree.Add_Points(PointNoNeedDownsample, false);
    add_point_size = PointToAdd.size() + PointNoNeedDownsample.size();
    kdtree_incremental_time = omp_get_wtime() - st_time;
}

PointCloudXYZI::Ptr pcl_wait_pub(new PointCloudXYZI());
PointCloudXYZI::Ptr pcl_wait_save(new PointCloudXYZI());
void publish_frame_world(rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubLaserCloudFull)
{
    if (scan_pub_en)
    {
        PointCloudXYZI::Ptr laserCloudFullRes(dense_pub_en ? feats_undistort : feats_down_body);
        int size = laserCloudFullRes->points.size();
        PointCloudXYZI::Ptr laserCloudWorld(
            new PointCloudXYZI(size, 1));

        for (int i = 0; i < size; i++)
        {
            RGBpointBodyToWorld(&laserCloudFullRes->points[i],
                                &laserCloudWorld->points[i]);
        }

        sensor_msgs::msg::PointCloud2 laserCloudmsg;
        pcl::toROSMsg(*laserCloudWorld, laserCloudmsg);
        // laserCloudmsg.header.stamp = ros::Time().fromSec(lidar_end_time);
        laserCloudmsg.header.stamp = get_ros_time(lidar_end_time);
        laserCloudmsg.header.frame_id = odom_frame;
        pubLaserCloudFull->publish(laserCloudmsg);
        publish_count.fetch_sub(PUBFRAME_PERIOD, std::memory_order_relaxed);
    }

    /**************** save map ****************/
    /* 1. make sure you have enough memories
    /* 2. noted that pcd save will influence the real-time performences **/
    /*
    if (pcd_save_en)
    {
        int size = feats_undistort->points.size();
        PointCloudXYZI::Ptr laserCloudWorld( \
                        new PointCloudXYZI(size, 1));

        for (int i = 0; i < size; i++)
        {
            RGBpointBodyToWorld(&feats_undistort->points[i], \
                                &laserCloudWorld->points[i]);
        }
        *pcl_wait_save += *laserCloudWorld;

        static int scan_wait_num = 0;
        scan_wait_num ++;
        if (pcl_wait_save->size() > 0 && pcd_save_interval > 0  && scan_wait_num >= pcd_save_interval)
        {
            pcd_index ++;
            string all_points_dir(string(string(ROOT_DIR) + "PCD/scans_") + to_string(pcd_index) + string(".pcd"));
            pcl::PCDWriter pcd_writer;
            cout << "current scan saved to /PCD/" << all_points_dir << endl;
            pcd_writer.writeBinary(all_points_dir, *pcl_wait_save);
            pcl_wait_save->clear();
            scan_wait_num = 0;
        }
    }
    */
}

void publish_frame_base(rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubLaserCloudFull_base)
{
    int size = feats_undistort->points.size();
    PointCloudXYZI::Ptr laserCloudIMUBody(new PointCloudXYZI(size, 1));

    for (int i = 0; i < size; i++)
    {
        RGBpointBodyLidarToIMU(&feats_undistort->points[i],
                               &laserCloudIMUBody->points[i]);
    }

    sensor_msgs::msg::PointCloud2 laserCloudmsg;
    pcl::toROSMsg(*laserCloudIMUBody, laserCloudmsg);
    laserCloudmsg.header.stamp = get_ros_time(lidar_end_time);
    laserCloudmsg.header.frame_id = body_frame;
    pubLaserCloudFull_base->publish(laserCloudmsg);
    publish_count.fetch_sub(PUBFRAME_PERIOD, std::memory_order_relaxed);
}

void publish_effect_world(rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubLaserCloudEffect)
{
    PointCloudXYZI::Ptr laserCloudWorld(
        new PointCloudXYZI(effct_feat_num, 1));
    for (int i = 0; i < effct_feat_num; i++)
    {
        RGBpointBodyToWorld(&laserCloudOri->points[i],
                            &laserCloudWorld->points[i]);
    }
    sensor_msgs::msg::PointCloud2 laserCloudFullRes3;
    pcl::toROSMsg(*laserCloudWorld, laserCloudFullRes3);
    laserCloudFullRes3.header.stamp = get_ros_time(lidar_end_time);
    laserCloudFullRes3.header.frame_id = odom_frame;
    pubLaserCloudEffect->publish(laserCloudFullRes3);
}

void publish_map(rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubLaserCloudMap)
{
    PointCloudXYZI::Ptr laserCloudFullRes(dense_pub_en ? feats_undistort : feats_down_body);
    int size = laserCloudFullRes->points.size();
    PointCloudXYZI::Ptr laserCloudWorld(
        new PointCloudXYZI(size, 1));

    for (int i = 0; i < size; i++)
    {
        RGBpointBodyToWorld(&laserCloudFullRes->points[i],
                            &laserCloudWorld->points[i]);
    }
    *pcl_wait_pub += *laserCloudWorld;

    sensor_msgs::msg::PointCloud2 laserCloudmsg;
    pcl::toROSMsg(*pcl_wait_pub, laserCloudmsg);
    // laserCloudmsg.header.stamp = ros::Time().fromSec(lidar_end_time);
    laserCloudmsg.header.stamp = get_ros_time(lidar_end_time);
    laserCloudmsg.header.frame_id = odom_frame;
    pubLaserCloudMap->publish(laserCloudmsg);

    // sensor_msgs::msg::PointCloud2 laserCloudMap;
    // pcl::toROSMsg(*featsFromMap, laserCloudMap);
    // laserCloudMap.header.stamp = get_ros_time(lidar_end_time);
    // laserCloudMap.header.frame_id = "camera_init";
    // pubLaserCloudMap->publish(laserCloudMap);
}

void save_to_pcd()
{
    pcl::PCDWriter pcd_writer;
    pcd_writer.writeBinary(map_file_path, *pcl_wait_pub);
}

template <typename T>
void set_posestamp(T &out)
{
    out.pose.position.x = state_point.pos(0);
    out.pose.position.y = state_point.pos(1);
    out.pose.position.z = state_point.pos(2);
    out.pose.orientation.x = geoQuat.x;
    out.pose.orientation.y = geoQuat.y;
    out.pose.orientation.z = geoQuat.z;
    out.pose.orientation.w = geoQuat.w;
}

Eigen::Matrix4d MakeTransformMatrix(const Eigen::Vector3d &translation, const Eigen::Vector3d &rpy)
{
    Eigen::AngleAxisd roll(rpy.x(), Eigen::Vector3d::UnitX());
    Eigen::AngleAxisd pitch(rpy.y(), Eigen::Vector3d::UnitY());
    Eigen::AngleAxisd yaw(rpy.z(), Eigen::Vector3d::UnitZ());

    Eigen::Matrix4d transform = Eigen::Matrix4d::Identity();
    transform.block<3, 3>(0, 0) = (roll * pitch * yaw).toRotationMatrix();
    transform.block<3, 1>(0, 3) = translation;
    return transform;
}

Eigen::Matrix4d CurrentOdomToBase()
{
    Eigen::Matrix4d odom_to_body = Eigen::Matrix4d::Identity();
    odom_to_body.block<3, 3>(0, 0) = state_point.rot.toRotationMatrix();
    odom_to_body.block<3, 1>(0, 3) = state_point.pos;
    return odom_to_body * body_to_base;
}

void set_pose_from_matrix(geometry_msgs::msg::Pose &out, const Eigen::Matrix4d &transform)
{
    Eigen::Quaterniond quat(transform.block<3, 3>(0, 0));
    quat.normalize();
    out.position.x = transform(0, 3);
    out.position.y = transform(1, 3);
    out.position.z = transform(2, 3);
    out.orientation.x = quat.x();
    out.orientation.y = quat.y();
    out.orientation.z = quat.z();
    out.orientation.w = quat.w();
}

void set_pose_from_matrix(geometry_msgs::msg::PoseWithCovariance &out, const Eigen::Matrix4d &transform)
{
    set_pose_from_matrix(out.pose, transform);
}

void publish_odometry(const rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr pubOdomAftMapped, std::unique_ptr<tf2_ros::TransformBroadcaster> &tf_br)
{
    const Eigen::Matrix4d odom_to_base = CurrentOdomToBase();

    odomAftMapped.header.frame_id = odom_frame;
    odomAftMapped.child_frame_id = base_frame;
    odomAftMapped.header.stamp = get_ros_time(lidar_end_time);
    set_pose_from_matrix(odomAftMapped.pose, odom_to_base);
    pubOdomAftMapped->publish(odomAftMapped);
    auto P = kf.get_P();
    for (int i = 0; i < 6; i++)
    {
        int k = i < 3 ? i + 3 : i - 3;
        odomAftMapped.pose.covariance[i * 6 + 0] = P(k, 3);
        odomAftMapped.pose.covariance[i * 6 + 1] = P(k, 4);
        odomAftMapped.pose.covariance[i * 6 + 2] = P(k, 5);
        odomAftMapped.pose.covariance[i * 6 + 3] = P(k, 0);
        odomAftMapped.pose.covariance[i * 6 + 4] = P(k, 1);
        odomAftMapped.pose.covariance[i * 6 + 5] = P(k, 2);
    }

    geometry_msgs::msg::TransformStamped trans;
    trans.header.frame_id = odom_frame;
    trans.header.stamp = odomAftMapped.header.stamp;
    trans.child_frame_id = base_frame;
    trans.transform.rotation.x = odomAftMapped.pose.pose.orientation.x;
    trans.transform.rotation.y = odomAftMapped.pose.pose.orientation.y;
    trans.transform.rotation.z = odomAftMapped.pose.pose.orientation.z;
    trans.transform.rotation.w = odomAftMapped.pose.pose.orientation.w;
    trans.transform.translation.x = odomAftMapped.pose.pose.position.x;
    trans.transform.translation.y = odomAftMapped.pose.pose.position.y;
    trans.transform.translation.z = odomAftMapped.pose.pose.position.z;
    tf_br->sendTransform(trans);
}

void publish_path(rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr pubPath)
{
    const Eigen::Matrix4d odom_to_base = CurrentOdomToBase();
    set_pose_from_matrix(msg_body_pose.pose, odom_to_base);
    msg_body_pose.header.stamp = get_ros_time(lidar_end_time); // ros::Time().fromSec(lidar_end_time);
    msg_body_pose.header.frame_id = odom_frame;

    /*** if path is too large, the rvis will crash ***/
    static int jjj = 0;
    jjj++;
    if (jjj % 10 == 0)
    {
        path.poses.push_back(msg_body_pose);
        pubPath->publish(path);
    }
}

void h_share_model(state_ikfom &s, esekfom::dyn_share_datastruct<double> &ekfom_data)
{
    double match_start = omp_get_wtime();
    laserCloudOri->clear();
    corr_normvect->clear();
    laserCloudOri->reserve(feats_down_size);
    corr_normvect->reserve(feats_down_size);
    if (point_selected_surf.size() != static_cast<size_t>(feats_down_size))
    {
        point_selected_surf.assign(feats_down_size, true);
        res_last.assign(feats_down_size, -1000.0f);
    }
    total_residual = 0.0;

/** closest surface search and residual computation **/
#ifdef MP_EN
    omp_set_num_threads(MP_PROC_NUM);
#pragma omp parallel for
#endif
    for (int i = 0; i < feats_down_size; i++)
    {
        PointType &point_body = feats_down_body->points[i];
        PointType &point_world = feats_down_world->points[i];

        /* transform to world frame */
        V3D p_body(point_body.x, point_body.y, point_body.z);
        V3D p_global(s.rot * (s.offset_R_L_I * p_body + s.offset_T_L_I) + s.pos);
        point_world.x = p_global(0);
        point_world.y = p_global(1);
        point_world.z = p_global(2);
        point_world.intensity = point_body.intensity;

        vector<float> pointSearchSqDis(NUM_MATCH_POINTS);

        auto &points_near = Nearest_Points[i];

        if (ekfom_data.converge)
        {
            /** Find the closest surfaces in the map **/
            ikdtree.Nearest_Search(point_world, NUM_MATCH_POINTS, points_near, pointSearchSqDis);
            point_selected_surf[i] = points_near.size() < NUM_MATCH_POINTS ? false : pointSearchSqDis[NUM_MATCH_POINTS - 1] > 5 ? false
                                                                                                                                : true;
        }

        if (!point_selected_surf[i])
            continue;

        VF(4)
        pabcd;
        point_selected_surf[i] = false;
        if (esti_plane(pabcd, points_near, 0.1f))
        {
            float pd2 = pabcd(0) * point_world.x + pabcd(1) * point_world.y + pabcd(2) * point_world.z + pabcd(3);
            float s = 1 - 0.9 * fabs(pd2) / sqrt(p_body.norm());

            if (s > 0.9)
            {
                point_selected_surf[i] = true;
                normvec->points[i].x = pabcd(0);
                normvec->points[i].y = pabcd(1);
                normvec->points[i].z = pabcd(2);
                normvec->points[i].intensity = pd2;
                res_last[i] = abs(pd2);
            }
        }
    }

    effct_feat_num = 0;

    for (int i = 0; i < feats_down_size; i++)
    {
        if (point_selected_surf[i])
        {
            laserCloudOri->push_back(feats_down_body->points[i]);
            corr_normvect->push_back(normvec->points[i]);
            total_residual += res_last[i];
            effct_feat_num++;
        }
    }

    if (effct_feat_num < 1)
    {
        ekfom_data.valid = false;
        std::cerr << "No Effective Points!" << std::endl;
        // ROS_WARN("No Effective Points! \n");
        return;
    }

    res_mean_last = total_residual / effct_feat_num;
    match_time += omp_get_wtime() - match_start;
    double solve_start_ = omp_get_wtime();

    /*** Computation of Measuremnt Jacobian matrix H and measurents vector ***/
    ekfom_data.h_x = MatrixXd::Zero(effct_feat_num, 12); // 23
    ekfom_data.h.resize(effct_feat_num);

    for (int i = 0; i < effct_feat_num; i++)
    {
        const PointType &laser_p = laserCloudOri->points[i];
        V3D point_this_be(laser_p.x, laser_p.y, laser_p.z);
        M3D point_be_crossmat;
        point_be_crossmat << SKEW_SYM_MATRX(point_this_be);
        V3D point_this = s.offset_R_L_I * point_this_be + s.offset_T_L_I;
        M3D point_crossmat;
        point_crossmat << SKEW_SYM_MATRX(point_this);

        /*** get the normal vector of closest surface/corner ***/
        const PointType &norm_p = corr_normvect->points[i];
        V3D norm_vec(norm_p.x, norm_p.y, norm_p.z);

        /*** calculate the Measuremnt Jacobian matrix H ***/
        V3D C(s.rot.conjugate() * norm_vec);
        V3D A(point_crossmat * C);
        if (extrinsic_est_en)
        {
            V3D B(point_be_crossmat * s.offset_R_L_I.conjugate() * C); // s.rot.conjugate()*norm_vec);
            ekfom_data.h_x.block<1, 12>(i, 0) << norm_p.x, norm_p.y, norm_p.z, VEC_FROM_ARRAY(A), VEC_FROM_ARRAY(B), VEC_FROM_ARRAY(C);
        }
        else
        {
            ekfom_data.h_x.block<1, 12>(i, 0) << norm_p.x, norm_p.y, norm_p.z, VEC_FROM_ARRAY(A), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0;
        }

        /*** Measuremnt: distance to the closest surface/corner ***/
        ekfom_data.h(i) = -norm_p.intensity;
    }
    solve_time += omp_get_wtime() - solve_start_;
}

class LaserMappingNode : public rclcpp::Node
{
public:
    void LoadSyncQueueParameters()
    {
        int max_lidar_buffer_size_param = static_cast<int>(max_lidar_buffer_size);
        int max_imu_buffer_size_param = static_cast<int>(max_imu_buffer_size);

        this->get_parameter_or<int>("sync.max_lidar_buffer_size", max_lidar_buffer_size_param, 10);
        this->get_parameter_or<int>("sync.max_imu_buffer_size", max_imu_buffer_size_param, 1000);
        this->get_parameter_or<double>("sync.max_imu_lag_before_drop", max_imu_lag_before_drop_sec, 0.2);
        this->get_parameter_or<bool>("sync.drop_stale_lidar_enable", drop_stale_lidar_enable, true);
        this->get_parameter_or<bool>("sync.diagnostics_enable", sync_diagnostics_enable, true);
        this->get_parameter_or<double>("sync.diagnostics_frequency", sync_diagnostics_frequency, 1.0);

        if (max_lidar_buffer_size_param < 1)
        {
            RCLCPP_WARN(this->get_logger(), "sync.max_lidar_buffer_size must be >= 1; using 1.");
            max_lidar_buffer_size_param = 1;
        }
        if (max_imu_buffer_size_param < 1)
        {
            RCLCPP_WARN(this->get_logger(), "sync.max_imu_buffer_size must be >= 1; using 1.");
            max_imu_buffer_size_param = 1;
        }
        if (max_imu_lag_before_drop_sec < 0.0)
        {
            RCLCPP_WARN(this->get_logger(), "sync.max_imu_lag_before_drop must be >= 0.0; using 0.0.");
            max_imu_lag_before_drop_sec = 0.0;
        }
        if (sync_diagnostics_frequency <= 0.0)
        {
            RCLCPP_WARN(this->get_logger(), "sync.diagnostics_frequency must be > 0.0; using 1.0.");
            sync_diagnostics_frequency = 1.0;
        }

        max_lidar_buffer_size = static_cast<size_t>(max_lidar_buffer_size_param);
        max_imu_buffer_size = static_cast<size_t>(max_imu_buffer_size_param);
    }

    LaserMappingNode(const rclcpp::NodeOptions &options = rclcpp::NodeOptions()) : Node("laser_mapping", options)
    {
        this->declare_parameter<bool>("publish.path_en", true);
        this->declare_parameter<bool>("publish.effect_map_en", false);
        this->declare_parameter<bool>("publish.map_en", false);
        this->declare_parameter<bool>("publish.scan_publish_en", true);
        this->declare_parameter<bool>("publish.dense_publish_en", true);
        this->declare_parameter<bool>("publish.scan_bodyframe_pub_en", true);
        this->declare_parameter<bool>("publish.scan_baseframe_pub_en", true);
        this->declare_parameter<int>("max_iteration", 4);
        this->declare_parameter<string>("map_file_path", "");
        this->declare_parameter<string>("common.lid_topic", "/livox/lidar");
        this->declare_parameter<string>("common.imu_topic", "/livox/imu");
        this->declare_parameter<string>("frames.odom_frame", fast_lio::kWorldFrame);
        this->declare_parameter<string>("frames.body_frame", fast_lio::kBodyFrame);
        this->declare_parameter<string>("frames.base_frame", fast_lio::kBaseFrame);
        this->declare_parameter<vector<double>>("frames.body_to_base.xyz", vector<double>{0.0, 0.0, 0.0});
        this->declare_parameter<vector<double>>("frames.body_to_base.rpy", vector<double>{0.0, 0.0, 0.0});
        this->declare_parameter<bool>("common.time_sync_en", false);
        this->declare_parameter<double>("common.time_offset_lidar_to_imu", 0.0);
        this->declare_parameter<int>("sync.max_lidar_buffer_size", 10);
        this->declare_parameter<int>("sync.max_imu_buffer_size", 1000);
        this->declare_parameter<double>("sync.max_imu_lag_before_drop", 0.2);
        this->declare_parameter<bool>("sync.drop_stale_lidar_enable", true);
        this->declare_parameter<bool>("sync.diagnostics_enable", true);
        this->declare_parameter<double>("sync.diagnostics_frequency", 1.0);
        this->declare_parameter<double>("filter_size_corner", 0.5);
        this->declare_parameter<double>("filter_size_surf", 0.5);
        this->declare_parameter<double>("filter_size_map", 0.5);
        this->declare_parameter<double>("cube_side_length", 200.);
        this->declare_parameter<float>("mapping.det_range", 300.);
        this->declare_parameter<double>("mapping.fov_degree", 180.);
        this->declare_parameter<double>("mapping.gyr_cov", 0.1);
        this->declare_parameter<double>("mapping.acc_cov", 0.1);
        this->declare_parameter<double>("mapping.b_gyr_cov", 0.0001);
        this->declare_parameter<double>("mapping.b_acc_cov", 0.0001);
        this->declare_parameter<double>("preprocess.blind", 0.01);
        this->declare_parameter<int>("preprocess.lidar_type", AVIA);
        this->declare_parameter<int>("preprocess.scan_line", 16);
        this->declare_parameter<int>("preprocess.timestamp_unit", US);
        this->declare_parameter<int>("preprocess.scan_rate", 10);
        this->declare_parameter<int>("point_filter_num", 2);
        this->declare_parameter<bool>("feature_extract_enable", false);
        this->declare_parameter<bool>("runtime_pos_log_enable", false);
        this->declare_parameter<bool>("mapping.extrinsic_est_en", true);
        this->declare_parameter<bool>("pcd_save.pcd_save_en", false);
        this->declare_parameter<int>("pcd_save.interval", -1);
        this->declare_parameter<vector<double>>("mapping.extrinsic_T", vector<double>());
        this->declare_parameter<vector<double>>("mapping.extrinsic_R", vector<double>());

        this->get_parameter_or<bool>("publish.path_en", path_en, true);
        this->get_parameter_or<bool>("publish.effect_map_en", effect_pub_en, false);
        this->get_parameter_or<bool>("publish.map_en", map_pub_en, false);
        this->get_parameter_or<bool>("publish.scan_publish_en", scan_pub_en, true);
        this->get_parameter_or<bool>("publish.dense_publish_en", dense_pub_en, true);
        this->get_parameter_or<bool>("publish.scan_bodyframe_pub_en", scan_body_pub_en, true);
        this->get_parameter_or<bool>("publish.scan_baseframe_pub_en", scan_base_pub_en, true);
        this->get_parameter_or<int>("max_iteration", NUM_MAX_ITERATIONS, 4);
        this->get_parameter_or<string>("map_file_path", map_file_path, "");
        this->get_parameter_or<string>("common.lid_topic", lid_topic, "/livox/lidar");
        this->get_parameter_or<string>("common.imu_topic", imu_topic, "/livox/imu");
        this->get_parameter_or<string>("frames.odom_frame", odom_frame, fast_lio::kWorldFrame);
        this->get_parameter_or<string>("frames.body_frame", body_frame, fast_lio::kBodyFrame);
        this->get_parameter_or<string>("frames.base_frame", base_frame, fast_lio::kBaseFrame);
        this->get_parameter_or<vector<double>>("frames.body_to_base.xyz", body_to_base_xyz, vector<double>{0.0, 0.0, 0.0});
        this->get_parameter_or<vector<double>>("frames.body_to_base.rpy", body_to_base_rpy, vector<double>{0.0, 0.0, 0.0});
        this->get_parameter_or<bool>("common.time_sync_en", time_sync_en, false);
        this->get_parameter_or<double>("common.time_offset_lidar_to_imu", time_diff_lidar_to_imu, 0.0);
        LoadSyncQueueParameters();
        this->get_parameter_or<double>("filter_size_corner", filter_size_corner_min, 0.5);
        this->get_parameter_or<double>("filter_size_surf", filter_size_surf_min, 0.5);
        this->get_parameter_or<double>("filter_size_map", filter_size_map_min, 0.5);
        this->get_parameter_or<double>("cube_side_length", cube_len, 200.f);
        this->get_parameter_or<float>("mapping.det_range", DET_RANGE, 300.f);
        this->get_parameter_or<double>("mapping.fov_degree", fov_deg, 180.f);
        this->get_parameter_or<double>("mapping.gyr_cov", gyr_cov, 0.1);
        this->get_parameter_or<double>("mapping.acc_cov", acc_cov, 0.1);
        this->get_parameter_or<double>("mapping.b_gyr_cov", b_gyr_cov, 0.0001);
        this->get_parameter_or<double>("mapping.b_acc_cov", b_acc_cov, 0.0001);
        this->get_parameter_or<double>("preprocess.blind", p_pre->blind, 0.01);
        this->get_parameter_or<int>("preprocess.lidar_type", p_pre->lidar_type, AVIA);
        this->get_parameter_or<int>("preprocess.scan_line", p_pre->N_SCANS, 16);
        this->get_parameter_or<int>("preprocess.timestamp_unit", p_pre->time_unit, US);
        this->get_parameter_or<int>("preprocess.scan_rate", p_pre->SCAN_RATE, 10);
        this->get_parameter_or<int>("point_filter_num", p_pre->point_filter_num, 2);
        this->get_parameter_or<bool>("feature_extract_enable", p_pre->feature_enabled, false);
        this->get_parameter_or<bool>("runtime_pos_log_enable", runtime_pos_log, 0);
        this->get_parameter_or<bool>("mapping.extrinsic_est_en", extrinsic_est_en, true);
        this->get_parameter_or<bool>("pcd_save.pcd_save_en", pcd_save_en, false);
        this->get_parameter_or<int>("pcd_save.interval", pcd_save_interval, -1);
        if (runtime_pos_log) time_log_entries.reserve(MAXN);
        this->get_parameter_or<vector<double>>("mapping.extrinsic_T", extrinT, vector<double>());
        this->get_parameter_or<vector<double>>("mapping.extrinsic_R", extrinR, vector<double>());

        if (body_to_base_xyz.size() != 3)
        {
            RCLCPP_WARN(this->get_logger(), "frames.body_to_base.xyz must have 3 values; using identity translation.");
            body_to_base_xyz = {0.0, 0.0, 0.0};
        }
        if (body_to_base_rpy.size() != 3)
        {
            RCLCPP_WARN(this->get_logger(), "frames.body_to_base.rpy must have 3 values; using identity rotation.");
            body_to_base_rpy = {0.0, 0.0, 0.0};
        }
        body_to_base = MakeTransformMatrix(
            Eigen::Vector3d(body_to_base_xyz[0], body_to_base_xyz[1], body_to_base_xyz[2]),
            Eigen::Vector3d(body_to_base_rpy[0], body_to_base_rpy[1], body_to_base_rpy[2]));

        RCLCPP_INFO(this->get_logger(), "p_pre->lidar_type %d", p_pre->lidar_type);
        RCLCPP_INFO(
            SyncLogger(),
            "Configured LiDAR/IMU time offset: %.6f s (time_sync_en=%s)",
            time_diff_lidar_to_imu,
            time_sync_en ? "true" : "false");
        RCLCPP_INFO(
            this->get_logger(),
            "FAST_LIO config summary:\n"
            "  frames: odom=%s body=%s base=%s | topics: lidar=%s imu=%s\n"
            "  sync: time_sync_en=%s time_offset_lidar_to_imu=%.6f\n"
            "  mapping: det_range=%.1f fov_degree=%.1f max_iteration=%d\n"
            "  filters: surf=%.3f map=%.3f point_filter_num=%d scan_rate=%d\n"
            "  extrinsic: estimate=%s T=[%.4f, %.4f, %.4f]",
            odom_frame.c_str(),
            body_frame.c_str(),
            base_frame.c_str(),
            lid_topic.c_str(),
            imu_topic.c_str(),
            time_sync_en ? "true" : "false",
            time_diff_lidar_to_imu,
            DET_RANGE,
            fov_deg,
            NUM_MAX_ITERATIONS,
            filter_size_surf_min,
            filter_size_map_min,
            p_pre->point_filter_num,
            p_pre->SCAN_RATE,
            extrinsic_est_en ? "true" : "false",
            extrinT.size() > 0 ? extrinT[0] : 0.0,
            extrinT.size() > 1 ? extrinT[1] : 0.0,
            extrinT.size() > 2 ? extrinT[2] : 0.0);

        path.header.stamp = this->get_clock()->now();
        path.header.frame_id = odom_frame;

        // /*** variables definition ***/
        // int effect_feat_num = 0, frame_num = 0;
        // double deltaT, deltaR, aver_time_consu = 0, aver_time_icp = 0, aver_time_match = 0, aver_time_incre = 0, aver_time_solve = 0, aver_time_const_H_time = 0;
        // bool flg_EKF_converged, EKF_stop_flg = 0;

        FOV_DEG = (fov_deg + 10.0) > 179.9 ? 179.9 : (fov_deg + 10.0);
        HALF_FOV_COS = cos((FOV_DEG) * 0.5 * PI_M / 180.0);

        _featsArray.reset(new PointCloudXYZI());

        downSizeFilterSurf.setLeafSize(filter_size_surf_min, filter_size_surf_min, filter_size_surf_min);
        downSizeFilterMap.setLeafSize(filter_size_map_min, filter_size_map_min, filter_size_map_min);

        Lidar_T_wrt_IMU << VEC_FROM_ARRAY(extrinT);
        Lidar_R_wrt_IMU << MAT_FROM_ARRAY(extrinR);
        p_imu->set_extrinsic(Lidar_T_wrt_IMU, Lidar_R_wrt_IMU);
        p_imu->set_gyr_cov(V3D(gyr_cov, gyr_cov, gyr_cov));
        p_imu->set_acc_cov(V3D(acc_cov, acc_cov, acc_cov));
        p_imu->set_gyr_bias_cov(V3D(b_gyr_cov, b_gyr_cov, b_gyr_cov));
        p_imu->set_acc_bias_cov(V3D(b_acc_cov, b_acc_cov, b_acc_cov));

        fill(epsi, epsi + 23, 0.001);
        kf.init_dyn_share(get_f, df_dx, df_dw, h_share_model, NUM_MAX_ITERATIONS, epsi);

        /*** debug record ***/
        EnsureFastLioOutputDirs(root_dir);

        if (runtime_pos_log)
        {
            string pos_log_dir = root_dir + "/Log/pos_log.txt";
            fp = fopen(pos_log_dir.c_str(), "w");

            fout_pre.open(DEBUG_FILE_DIR("mat_pre.txt"), ios::out);
            fout_out.open(DEBUG_FILE_DIR("mat_out.txt"), ios::out);
            fout_dbg.open(DEBUG_FILE_DIR("dbg.txt"), ios::out);
            if (fp == nullptr || !fout_pre || !fout_out || !fout_dbg)
            {
                RCLCPP_ERROR(this->get_logger(), "Failed to open FAST_LIO runtime log files under %s/Log; disabling runtime_pos_log.", root_dir.c_str());
                runtime_pos_log = false;
                time_log_entries.clear();
                time_log_entries.shrink_to_fit();
                if (fp != nullptr)
                {
                    fclose(fp);
                    fp = nullptr;
                }
                fout_pre.close();
                fout_out.close();
                fout_dbg.close();
            }
        }

        /*** ROS subscribe initialization ***/
        if (p_pre->lidar_type == AVIA)
        {
            sub_pcl_livox_ = this->create_subscription<livox_ros_driver2::msg::CustomMsg>(lid_topic, 20, livox_pcl_cbk);
            // sub_pcl_livox_ = this->create_subscription<livox_interfaces::msg::CustomMsg>(lid_topic, 20, livox_pcl_cbk);
        }
        else
        {
            sub_pcl_pc_ = this->create_subscription<sensor_msgs::msg::PointCloud2>(lid_topic, rclcpp::SensorDataQoS(), standard_pcl_cbk);
        }
        sub_imu_ = this->create_subscription<sensor_msgs::msg::Imu>(imu_topic, 200, imu_cbk);
        pubLaserCloudFull_ = this->create_publisher<sensor_msgs::msg::PointCloud2>("/cloud_registered_odom", 20);
        pubLaserCloudFull_body_ = this->create_publisher<sensor_msgs::msg::PointCloud2>("/cloud_registered_imu", 20);
        pubLaserCloudEffect_ = this->create_publisher<sensor_msgs::msg::PointCloud2>("/cloud_effected_1", 20);
        pubLaserCloudMap_ = this->create_publisher<sensor_msgs::msg::PointCloud2>("/cloud_map", 20);
        pubOdomAftMapped_ = this->create_publisher<nav_msgs::msg::Odometry>("/odom_lio", 20);
        pubPath_ = this->create_publisher<nav_msgs::msg::Path>("/path_lio", 20);
        pubSyncDiagnostics_ = this->create_publisher<diagnostic_msgs::msg::DiagnosticArray>("/fast_lio/sync_diagnostics", 10);
        tf_broadcaster_ = std::make_unique<tf2_ros::TransformBroadcaster>(*this);

        //------------------------------------------------------------------------------------------------------
        auto period_ms = std::chrono::milliseconds(static_cast<int64_t>(1000.0 / 100.0));
        timer_ = rclcpp::create_timer(this, this->get_clock(), period_ms, std::bind(&LaserMappingNode::timer_callback, this));

        auto map_period_ms = std::chrono::milliseconds(static_cast<int64_t>(1000.0));
        map_pub_timer_ = rclcpp::create_timer(this, this->get_clock(), map_period_ms, std::bind(&LaserMappingNode::map_publish_callback, this));

        if (sync_diagnostics_enable)
        {
            auto sync_diagnostics_period_ms = std::chrono::milliseconds(static_cast<int64_t>(1000.0 / sync_diagnostics_frequency));
            sync_diagnostics_timer_ = rclcpp::create_timer(this, this->get_clock(), sync_diagnostics_period_ms, std::bind(&LaserMappingNode::sync_diagnostics_callback, this));
        }

        map_save_srv_ = this->create_service<std_srvs::srv::Trigger>("map_save", std::bind(&LaserMappingNode::map_save_callback, this, std::placeholders::_1, std::placeholders::_2));

        RCLCPP_INFO(this->get_logger(), "Node init finished.");
    }

    ~LaserMappingNode()
    {
        fout_out.close();
        fout_pre.close();
        fout_dbg.close();
        if (fp != nullptr)
        {
            fclose(fp);
            fp = nullptr;
        }
    }

private:
    void timer_callback()
    {
        if (sync_packages(Measures))
        {
            if (flg_first_scan)
            {
                first_lidar_time = Measures.lidar_beg_time;
                p_imu->first_lidar_time = first_lidar_time;
                flg_first_scan = false;
                return;
            }

            double t0, t1, t2, t3, t4, t5, match_start, solve_start, svd_time;

            match_time = 0;
            kdtree_search_time = 0.0;
            solve_time = 0;
            solve_const_H_time = 0;
            svd_time = 0;
            t0 = omp_get_wtime();

            p_imu->Process(Measures, kf, feats_undistort);
            state_point = kf.get_x();
            pos_lid = state_point.pos + state_point.rot * state_point.offset_T_L_I;

            if (feats_undistort->empty() || (feats_undistort == NULL))
            {
                RCLCPP_WARN(this->get_logger(), "No point, skip this scan!\n");
                return;
            }

            flg_EKF_inited = (Measures.lidar_beg_time - first_lidar_time) < INIT_TIME ? false : true;
            /*** Segment the map in lidar FOV ***/
            lasermap_fov_segment();

            /*** downsample the feature points in a scan ***/
            downSizeFilterSurf.setInputCloud(feats_undistort);
            downSizeFilterSurf.filter(*feats_down_body);
            t1 = omp_get_wtime();
            feats_down_size = feats_down_body->points.size();
            /*** initialize the map kdtree ***/
            if (ikdtree.Root_Node == nullptr)
            {
                RCLCPP_INFO(this->get_logger(), "Initialize the map kdtree");
                if (feats_down_size > 5)
                {
                    ikdtree.set_downsample_param(filter_size_map_min);
                    feats_down_world->resize(feats_down_size);
                    for (int i = 0; i < feats_down_size; i++)
                    {
                        pointBodyToWorld(&(feats_down_body->points[i]), &(feats_down_world->points[i]));
                    }
                    ikdtree.Build(feats_down_world->points);
                }
                return;
            }
            int featsFromMapNum = ikdtree.validnum();
            kdtree_size_st = ikdtree.size();

            // cout<<"[ mapping ]: In num: "<<feats_undistort->points.size()<<" downsamp "<<feats_down_size<<" Map num: "<<featsFromMapNum<<"effect num:"<<effct_feat_num<<endl;

            /*** ICP and iterated Kalman filter update ***/
            if (feats_down_size < 5)
            {
                RCLCPP_WARN(this->get_logger(), "No point, skip this scan!\n");
                return;
            }

            normvec->resize(feats_down_size);
            feats_down_world->resize(feats_down_size);

            V3D ext_euler = SO3ToEuler(state_point.offset_R_L_I);
            if (runtime_pos_log && fout_pre)
            {
                fout_pre << setw(20) << Measures.lidar_beg_time - first_lidar_time << " " << euler_cur.transpose() << " " << state_point.pos.transpose() << " " << ext_euler.transpose() << " " << state_point.offset_T_L_I.transpose() << " " << state_point.vel.transpose()
                         << " " << state_point.bg.transpose() << " " << state_point.ba.transpose() << " " << state_point.grav << endl;
            }

            if (0) // If you need to see map point, change to "if(1)"
            {
                PointVector().swap(ikdtree.PCL_Storage);
                ikdtree.flatten(ikdtree.Root_Node, ikdtree.PCL_Storage, NOT_RECORD);
                featsFromMap->clear();
                featsFromMap->points = ikdtree.PCL_Storage;
            }

            pointSearchInd_surf.resize(feats_down_size);
            Nearest_Points.resize(feats_down_size);
            int rematch_num = 0;
            bool nearest_search_en = true; //

            t2 = omp_get_wtime();

            /*** iterated state estimation ***/
            double t_update_start = omp_get_wtime();
            double solve_H_time = 0;
            kf.update_iterated_dyn_share_modified(LASER_POINT_COV, solve_H_time);
            state_point = kf.get_x();
            euler_cur = SO3ToEuler(state_point.rot);
            pos_lid = state_point.pos + state_point.rot * state_point.offset_T_L_I;
            geoQuat.x = state_point.rot.coeffs()[0];
            geoQuat.y = state_point.rot.coeffs()[1];
            geoQuat.z = state_point.rot.coeffs()[2];
            geoQuat.w = state_point.rot.coeffs()[3];

            double t_update_end = omp_get_wtime();

            /******* Publish odometry *******/
            publish_odometry(pubOdomAftMapped_, tf_broadcaster_);

            /*** add the feature points to map kdtree ***/
            t3 = omp_get_wtime();
            map_incremental();
            t5 = omp_get_wtime();

            /******* Publish points *******/
            if (path_en)
                publish_path(pubPath_);
            if (scan_pub_en)
                publish_frame_world(pubLaserCloudFull_);
            if (scan_pub_en && scan_base_pub_en)
                publish_frame_base(pubLaserCloudFull_body_);
            if (effect_pub_en)
                publish_effect_world(pubLaserCloudEffect_);
            // if (map_pub_en) publish_map(pubLaserCloudMap_);

            /*** Debug variables ***/
            if (runtime_pos_log)
            {
                frame_num++;
                kdtree_size_end = ikdtree.size();
                aver_time_consu = aver_time_consu * (frame_num - 1) / frame_num + (t5 - t0) / frame_num;
                aver_time_icp = aver_time_icp * (frame_num - 1) / frame_num + (t_update_end - t_update_start) / frame_num;
                aver_time_match = aver_time_match * (frame_num - 1) / frame_num + (match_time) / frame_num;
                aver_time_incre = aver_time_incre * (frame_num - 1) / frame_num + (kdtree_incremental_time) / frame_num;
                aver_time_solve = aver_time_solve * (frame_num - 1) / frame_num + (solve_time + solve_H_time) / frame_num;
                aver_time_const_H_time = aver_time_const_H_time * (frame_num - 1) / frame_num + solve_time / frame_num;
                if (time_log_entries.size() < MAXN)
                {
                    time_log_entries.push_back({
                        Measures.lidar_beg_time,
                        t5 - t0,
                        static_cast<int>(feats_undistort->points.size()),
                        kdtree_incremental_time,
                        kdtree_search_time,
                        kdtree_delete_counter,
                        kdtree_delete_time,
                        kdtree_size_st,
                        kdtree_size_end,
                        aver_time_consu,
                        add_point_size,
                        last_preprocess_time.load(std::memory_order_relaxed),
                    });
                    time_log_counter++;
                }
                printf("[ mapping ]: time: IMU + Map + Input Downsample: %0.6f ave match: %0.6f ave solve: %0.6f  ave ICP: %0.6f  map incre: %0.6f ave total: %0.6f icp: %0.6f construct H: %0.6f \n", t1 - t0, aver_time_match, aver_time_solve, t3 - t1, t5 - t3, aver_time_consu, aver_time_icp, aver_time_const_H_time);
                ext_euler = SO3ToEuler(state_point.offset_R_L_I);
                fout_out << setw(20) << Measures.lidar_beg_time - first_lidar_time << " " << euler_cur.transpose() << " " << state_point.pos.transpose() << " " << ext_euler.transpose() << " " << state_point.offset_T_L_I.transpose() << " " << state_point.vel.transpose()
                         << " " << state_point.bg.transpose() << " " << state_point.ba.transpose() << " " << state_point.grav << " " << feats_undistort->points.size() << endl;
                dump_lio_state_to_log(fp);
            }
        }
    }

    void map_publish_callback()
    {
        if (map_pub_en)
            publish_map(pubLaserCloudMap_);
    }

    void sync_diagnostics_callback()
    {
        diagnostic_msgs::msg::DiagnosticArray diagnostics;
        diagnostics.header.stamp = this->get_clock()->now();

        diagnostic_msgs::msg::DiagnosticStatus status;
        status.name = "fast_lio_sync";
        status.hardware_id = "fast_lio";
        status.level = diagnostic_msgs::msg::DiagnosticStatus::OK;
        status.message = "FAST_LIO sync buffers are within configured limits.";

        size_t lidar_buffer_size = 0;
        size_t imu_buffer_size = 0;
        double imu_lag_to_lidar_end_sec = last_imu_lag_to_lidar_end_sec.load(std::memory_order_relaxed);
        double lidar_output_age_sec = 0.0;
        const double now_sec = this->get_clock()->now().seconds();
        {
            std::lock_guard<std::mutex> lock(mtx_buffer);
            lidar_buffer_size = lidar_buffer.size();
            imu_buffer_size = imu_buffer.size();
            if (lidar_end_time > 0.0)
            {
                lidar_output_age_sec = now_sec - lidar_end_time;
            }
        }

        if (imu_lag_to_lidar_end_sec > max_imu_lag_before_drop_sec || lidar_buffer_size >= max_lidar_buffer_size)
        {
            status.level = diagnostic_msgs::msg::DiagnosticStatus::WARN;
            status.message = "FAST_LIO sync buffers are lagging or near capacity.";
        }

        auto add_value = [&status](const std::string &key, const std::string &value) {
            diagnostic_msgs::msg::KeyValue kv;
            kv.key = key;
            kv.value = value;
            status.values.push_back(kv);
        };
        auto add_number = [&add_value](const std::string &key, auto value) {
            std::ostringstream stream;
            stream << value;
            add_value(key, stream.str());
        };

        add_number("lidar_buffer_size", lidar_buffer_size);
        add_number("imu_buffer_size", imu_buffer_size);
        add_number("imu_lag_to_lidar_end_sec", imu_lag_to_lidar_end_sec);
        add_number("lidar_output_age_sec", lidar_output_age_sec);
        add_number("total_dropped_lidar_frames", total_dropped_lidar_frames.load(std::memory_order_relaxed));
        add_number("last_dropped_lidar_frames", last_dropped_lidar_frames.load(std::memory_order_relaxed));
        add_number("total_trimmed_lidar_frames", total_trimmed_lidar_frames.load(std::memory_order_relaxed));
        add_number("total_trimmed_imu_msgs", total_trimmed_imu_msgs.load(std::memory_order_relaxed));
        add_number("max_lidar_buffer_size", max_lidar_buffer_size);
        add_number("max_imu_buffer_size", max_imu_buffer_size);
        add_number("max_imu_lag_before_drop_sec", max_imu_lag_before_drop_sec);

        diagnostics.status.push_back(status);
        pubSyncDiagnostics_->publish(diagnostics);
    }

    void map_save_callback(std_srvs::srv::Trigger::Request::ConstSharedPtr req, std_srvs::srv::Trigger::Response::SharedPtr res)
    {
        RCLCPP_INFO(this->get_logger(), "Saving map to %s...", map_file_path.c_str());
        (void)req;
        if (pcl_wait_pub->empty())
        {
            res->success = false;
            res->message = "Map buffer is empty.";
        }
        else
        {
            save_to_pcd();
            res->success = true;
            res->message = "Map saved.";
        }
    }

private:
    rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubLaserCloudFull_;
    rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubLaserCloudFull_body_;
    rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubLaserCloudEffect_;
    rclcpp::Publisher<sensor_msgs::msg::PointCloud2>::SharedPtr pubLaserCloudMap_;
    rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr pubOdomAftMapped_;
    rclcpp::Publisher<nav_msgs::msg::Path>::SharedPtr pubPath_;
    rclcpp::Publisher<diagnostic_msgs::msg::DiagnosticArray>::SharedPtr pubSyncDiagnostics_;
    rclcpp::Subscription<sensor_msgs::msg::Imu>::SharedPtr sub_imu_;
    rclcpp::Subscription<sensor_msgs::msg::PointCloud2>::SharedPtr sub_pcl_pc_;
    rclcpp::Subscription<livox_ros_driver2::msg::CustomMsg>::SharedPtr sub_pcl_livox_;
    // rclcpp::Subscription<livox_interfaces::msg::CustomMsg>::SharedPtr sub_pcl_livox_;

    std::unique_ptr<tf2_ros::TransformBroadcaster> tf_broadcaster_;
    rclcpp::TimerBase::SharedPtr timer_;
    rclcpp::TimerBase::SharedPtr map_pub_timer_;
    rclcpp::TimerBase::SharedPtr sync_diagnostics_timer_;
    rclcpp::Service<std_srvs::srv::Trigger>::SharedPtr map_save_srv_;

    bool effect_pub_en = false, map_pub_en = false;
    int effect_feat_num = 0, frame_num = 0;
    double deltaT, deltaR, aver_time_consu = 0, aver_time_icp = 0, aver_time_match = 0, aver_time_incre = 0, aver_time_solve = 0, aver_time_const_H_time = 0;
    bool flg_EKF_converged, EKF_stop_flg = 0;
    double epsi[23] = {0.001};

    FILE *fp = nullptr;
    ofstream fout_pre, fout_out, fout_dbg;
};

int main(int argc, char **argv)
{
    rclcpp::init(argc, argv);

    signal(SIGINT, SigHandle);

    auto node = std::make_shared<LaserMappingNode>();
    rclcpp::executors::MultiThreadedExecutor executor;
    executor.add_node(node);
    executor.spin();

    if (rclcpp::ok())
        rclcpp::shutdown();
    /**************** save map ****************/
    /* 1. make sure you have enough memories
    /* 2. pcd save will largely influence the real-time performences **/
    if (pcl_wait_save->size() > 0 && pcd_save_en)
    {
        string file_name = string("scans.pcd");
        string all_points_dir(string(string(ROOT_DIR) + "PCD/") + file_name);
        pcl::PCDWriter pcd_writer;
        cout << "current scan saved to /PCD/" << file_name << endl;
        pcd_writer.writeBinary(all_points_dir, *pcl_wait_save);
    }

    if (runtime_pos_log)
    {
        vector<double> t, s_vec, s_vec2, s_vec3, s_vec4, s_vec5, s_vec6, s_vec7;
        FILE *fp2 = nullptr;
        string log_dir = root_dir + "/Log/fast_lio_time_log.csv";
        fp2 = fopen(log_dir.c_str(), "w");
        if (fp2 == nullptr)
        {
            std::cerr << "Failed to open FAST_LIO time log at " << log_dir << std::endl;
            return 0;
        }
        fprintf(fp2, "time_stamp, total time, scan point size, incremental time, search time, delete size, delete time, tree size st, tree size end, add point size, preprocess time\n");
        for (const auto &entry : time_log_entries)
        {
            fprintf(fp2, "%0.8f,%0.8f,%d,%0.8f,%0.8f,%d,%0.8f,%d,%d,%d,%0.8f\n",
                    entry.timestamp,
                    entry.total_time,
                    entry.scan_point_size,
                    entry.incremental_time,
                    entry.search_time,
                    entry.delete_size,
                    entry.delete_time,
                    entry.tree_size_start,
                    entry.tree_size_end,
                    entry.add_point_size,
                    entry.preprocess_time);
            t.push_back(entry.timestamp);
            s_vec.push_back(entry.average_total_time);
            s_vec2.push_back(entry.incremental_time + entry.delete_time);
            s_vec3.push_back(entry.search_time);
            s_vec5.push_back(entry.total_time);
        }
        fclose(fp2);
    }

    return 0;
}
