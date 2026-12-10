> ROS2 叉重力维护者: [Ericsiii](https://github.com/Ericsii)

<a id="related-works-and-extended-application"></a>
## 相关著作和扩展应用

**SLAM :**

1. [ikd-Tree](https://github.com/hku-mars/ikd-Tree): 最新动态 KD- 3D的调味料 kNN 搜索。 搜索。
2. [R2LIVE](https://github.com/hku-mars/r2live):高精度LiDAR-惰性-视觉聚变工作,使用 FAST - LIO 作为LiDAR-惰性前端.
3. [LI_Init](https://github.com/hku-mars/LiDAR_IMU_Init):一个坚固的,实时的LiDAR- IMU extrinsic初始化和同步包.
4. [FAST-LIO-LOCALIZATION](https://github.com/HViktorTsoi/FAST_LIO_LOCALIZATION): 一体化 FAST-LIO 与 **Re-localization** 函数模块。

**控制和计划:**

1. [IKFOM](https://github.com/hku-mars/IKFoM):用于快速和高精度的马尼弗尔·卡尔曼滤波器的工具箱.
2. [UAV Avoiding Dynamic Obstacles](https://github.com/hku-mars/dyn_small_obs_avoidance): 执行 FAST-LIO  在机器人的计划。
3. [UGV Demo](https://www.youtube.com/watch?v=wikgrQbE6Cs): 不同马尼弗斯上轨迹跟踪的模型预测控制.
4. [Bubble Planner](https://arxiv.org/abs/2202.12177): 利用退位走廊规划高速平滑四方轨道.

<!-- 10. [**FAST-LIVO**](https://github.com/hku-mars/FAST-LIVO): Fast and Tightly-coupled Sparse-Direct LiDAR-Inertial-Visual Odometry. -->

<a id="fast-lio"></a>
## FAST - LIO
**FAST - LIO** (Fast LiDAR-Intertial Odometry)是一个计算效率高且坚固的LiDAR-intertial odometry软件包,它将LiDAR的特征点与 IMU 数据使用紧密连接的扩展卡尔曼过滤器,以便在发生退化的快速、吵闹或杂乱的环境中进行强力导航。
1. 快速迭代的Kalman滤波器,用于优化偏振仪;
2.  在最稳定的环境中自动初始化;
3. 平行 KD- 进行搜索以减少计算;

<a id="fast-lio-20-2021-07-05-update"></a>
## FAST-LIO 2.0 (2021-07-05 更新) .
<!-- ![image](doc/real_experiment2.gif) -->
<!-- [![Watch the video](doc/real_exp_2.png)](https://youtu.be/2OvjGnxszf8) -->
<div align="left">
<img src="doc/real_experiment2.gif" width=49.6% />
<img src="doc/ulhkwh_fastlio.gif" width = 49.6% >
</div>

**相关视频 :**  [FAST-LIO2](https://youtu.be/2OvjGnxszf8),  [FAST-LIO1](https://youtu.be/iYCY6T79oNU)

**Pipeline:**
<div align="center">
<img src="doc/overview_fastlio2.svg" width=99% />
</div>

** 新特性 :**
1. 使用递增绘图 [ikd-Tree](https://github.com/hku-mars/ikd-Tree),实现更快的速度和超过100赫兹的LiDAR速率.
2.  在Raw LiDAR 点上直接测量(扫描成映射)(feature 提取可以被禁用),实现更好的准确性.
3.  由于对特征提取没有要求, FAST - LIO2 可以支持许多类型的LiDAR,包括旋转(Velodyne,Ouster)和固态(Livox Avia, Horizon, MID -70)LiDARs,并且可以很容易地扩展支持更多的LiDARs.
4. 对外支援 IMU .
5. 支助 ARM- 包括Khadas在内的基于平台 VIM3,尼维达 TX2树莓 Pi 4B(8G) RAM).

**相关文件**:

[FAST-LIO2: Fast Direct LiDAR-inertial Odometry](doc/Fast_LIO_2.pdf)

[FAST-LIO: A Fast, Robust LiDAR-inertial Odometry Package by Tightly-Coupled Iterated Kalman Filter](https://arxiv.org/abs/2010.08196)

**Contributors**

[Wei Xu 徐威](https://github.com/XW-HKU)，[Yixi Cai 蔡逸熙](https://github.com/Ecstasy-EC)，[Dongjiao He 贺东娇](https://github.com/Joanna-HE)，[Fangcheng Zhu 朱方程](https://github.com/zfc-zfc)，[Jiarong Lin 林家荣](https://github.com/ziv-lin)，[Zheng Liu 刘政](https://github.com/Zale-Liu), [Borong Yuan](https://github.com/borongyuan)

<!-- <div align="center">
    <img src="doc/results/HKU_HW.png" width = 49% >
    <img src="doc/results/HKU_MB_001.png" width = 49% >
</div> -->

<a id="1-prerequisites"></a>
## 1. 先决条件
<a id="11-ubuntu-and-ros"></a>
### 1.1 **Ubuntu** 和 **ROS**
**Ubuntu  ⁇   20.04  .**

The ** 从 apt 默认** PCL 爱根就足够了 FAST-LIO 正常工作时。

ROS 2 最低版本为 Foxy，上游建议使用 Humble。[ROS 2 安装说明](https://docs.ros.org/en/humble/Installation.html)

<a id="12-pcl--eigen"></a>
### 1.2. **PCL 爱根 爱根**
PCL 最低版本为 1.8。[PCL 安装说明](https://pointclouds.org/downloads/#linux)

Eigen 最低版本为 3.3.4。[Eigen 安装说明](http://eigen.tuxfamily.org/index.php?title=Main_Page)

### <span id="1.3">1.3. **livox_ros_driver2**</span>
Follow [livox_ros_driver2 Installation](https://github.com/Livox-SDK/livox_ros_driver2).

 你也可以使用我修改过的 [livox_ros_driver2](https://github.com/Ericsii/livox_ros_driver2/tree/feature/use-standard-unit)

 * 说明:*
- 运行 FAST-LIO 启动文件前，先安装 Livox ROS 驱动并加载其工作区环境。
- 如何源头? 最简单的方式是添加行 ``` source $Livox_ros_driver_dir$/devel/setup.bash ``` 转到文件末尾 ``` ~/.bashrc ```中,从何处 ``` $Livox_ros_driver_dir$ ```  是livox ros 驱动工作空间的目录( 应该是 ``` ws_livox ```  目录,如果您完全遵循livox官方文档的话。


<a id="2-build"></a>
## 2. 建设
克隆存储器和折叠器 :

```bash
    cd <ros2_ws>/src # cd into a ros2 workspace folder
    git clone https://github.com/Ericsii/FAST_LIO_ROS2.git --recursive
    cd ..
    rosdep install --from-paths src --ignore-src -y
    colcon build --symlink-install
    . ./install/setup.bash # use setup.zsh if use zsh
```
- **记住要源 livox_ros_driver 建构前( 遵循 [1.3 livox_ros_driver](#1.3))**
-  如果您想要使用 PCL 的自定义构建,请在 ~/.bashrc 中添加以下一行
```export PCL_ROOT={CUSTOM_PCL_PATH}```
## 3. Directly run
Noted:

A. Please make sure the IMU and LiDAR are **Synchronized**, that's important.

B. The warning message "Failed to find match for field 'time'." means the timestamps of each LiDAR points are missed in the rosbag file. That is important for the forward propagation and backwark propagation.

C. We recommend to set the **extrinsic_est_en** to false if the extrinsic is give. As for the extrinsic initiallization, please refer to our recent work: [**Robust Real-time LiDAR-inertial Initialization**](https://github.com/hku-mars/LiDAR_IMU_Init).

### 3.1 Run use ros launch
Connect to your PC to Livox LiDAR by following  [Livox-ros-driver2 installation](https://github.com/Livox-SDK/livox_ros_driver2), then
```bash
cd <ros2_ws>
. install/setup.bash # use setup.zsh if use zsh
ros2 launch fast_lio mapping.launch.py config_file:=avia.yaml
```

Change `config_file` parameter to other yaml file under config directory as you need.

Launch livox ros driver. Use MID360 as an example.

```bash
ros2 launch livox_ros_driver2 msg_MID360_launch.py
```

- For livox serials, FAST-LIO only support the data collected by the ``` livox_lidar_msg.launch ``` since only its ``` livox_ros_driver2/CustomMsg ``` data structure produces the timestamp of each LiDAR point which is very important for the motion undistortion. ``` livox_lidar.launch ``` can not produce it right now.
- If you want to change the frame rate, please modify the **publish_freq** parameter in the [livox_lidar_msg.launch](https://github.com/Livox-SDK/livox_ros_driver/blob/master/livox_ros_driver2/launch/livox_lidar_msg.launch) of [Livox-ros-driver](https://github.com/Livox-SDK/livox_ros_driver2) before make the livox_ros_driver pakage.

### 3.2 For Livox serials with external IMU

mapping_avia.launch theratically supports mid-70, mid-40 or other livox serial LiDAR, but need to setup some parameters befor run:

Edit ``` config/avia.yaml ``` to set the below parameters:

1. LiDAR point cloud topic name: ``` lid_topic ```
2. IMU topic name: ``` imu_topic ```
3. Translational extrinsic: ``` extrinsic_T ```
4. Rotational extrinsic: ``` extrinsic_R ``` (only support rotation matrix)
- The extrinsic parameters in FAST-LIO is defined as the LiDAR's pose (position and rotation matrix) in IMU body frame (i.e. the IMU is the base frame). They can be found in the official manual.
- FAST-LIO produces a very simple software time sync for livox LiDAR, set parameter ```time_sync_en``` to ture to turn on. But turn on **ONLY IF external time synchronization is really not possible**, since the software time sync cannot make sure accuracy.

### 3.4 PCD file save

1. Enable `pcd_save.pcd_save_en` in the config file and set the `map_file_path` to the path where the map will be saved.
2. Launch the fastlio2 according to README.
3. Open RQt and switch to `Plugins->Services->Service Caller`. Trigger the service `/map_save`, then the pcd map file will be generated

```pcl_viewer scans.pcd``` can visualize the point clouds.

*Tips for pcl_viewer:*
- change what to visualize/color by pressing keyboard 1,2,3,4,5 when pcl_viewer is running. 
```
    1 is all random
    2 is X values
    3 is Y values
    4 is Z values
    5 is intensity
```

## 4. Rosbag Example
### 4.1 Livox Avia Rosbag
<div align="left">
<img src="doc/results/HKU_LG_Indoor.png" width=47% />
<img src="doc/results/HKU_MB_002.png" width = 51% >

Files: Can be downloaded from [google drive](https://drive.google.com/drive/folders/1CGYEJ9-wWjr8INyan6q1BZz_5VtGB-fP?usp=sharing)**!!!This ros1 bag should be convert to ros2!!!**

Run:
```bash
ros2 launch fast_lio mapping.launch.py config_path:=<path_to_your_config_file>
ros2 bag play <your_bag_dir>

```

<a id="42-velodyne-hdl-32e-rosbag"></a>
### 4.2  维洛德内  HDL  - 32E 罗斯巴格

**NCLT  数据集**: 找到原始本文件 [here](http://robots.engin.umich.edu/nclt/).

 我们生产 [Rosbag Files](https://drive.google.com/drive/folders/1VBK5idI1oyW0GC_I_Hxh63aqam3nocNK?usp=sharing) 和 [a python script](https://drive.google.com/file/d/1leh7DxbHx29DyS1NJkvEfeNJoccxH7XM/view) 生成 Rosbag 文件 : ```python3 sensordata_to_rosbag_fastlio.py bin_file_dir bag_name.bag```** 这袋罗斯一号应该转换成罗斯二号!**  要将 ros1 袋转换为 ros2 袋, 请跟随文档 [Convert rosbag versions](https://ternaris.gitlab.io/rosbags/topics/convert.html)

Run:
```
roslaunch fast_lio mapping_velodyne.launch
rosbag play YOUR_DOWNLOADED.bag
```

<a id="5implementation-on-uav"></a>
## 5.Implementation 打开 UAV
以验证其稳健性和计算效率 FAST-LIO  在实际的移动机器人中,我们建造一个小型的四重奏,可以搭载一个Livox Avia LiDAR, 70度的FOV和1度的FOV. DJI 机载计算机的操纵器 2-C 1.8 GHz 英特尔 i7-8550U CPU 和8个G RAM,如下文所示。

 这主要结构 UAV 3d 打印(铝或 PLA),未来.stl文件将开源.

<div align="center">
    <img src="doc/uav01.jpg" width=40.5% >
    <img src="doc/uav_system.png" width=57% >
</div>

## 6.Acknowledgments

 谢谢 LOAM(J.张和S. Singh. LOAM: Lidar Odometry and Maging in Real-time), 互联网档案馆的存档,存档日期2014-03-02. : Lidar Odometry and Magazine in Real-time,. [Livox_Mapping](https://github.com/Livox-SDK/livox_mapping), [LINS](https://github.com/ChaoqinRobotics/LINS---LiDAR-inertial-SLAM) 和 [Loam_Livox](https://github.com/hku-mars/loam_livox).
