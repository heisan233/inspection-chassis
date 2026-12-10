<a id="livox-ros-driver-2"></a>
# Livox ROS Driver 2

Livox ROS Driver 2 是 Livox 激光雷达的第二代 ROS 驱动。本版本适用于 ROS 2 Humble。上游将它用于调试和测试，量产前需要按应用需求优化。

<a id="1-preparation"></a>
## 1. 准备

<a id="11-os-requirements"></a>
### 1.1 系统要求

使用 Ubuntu 22.04 和 ROS 2 Humble。工作区通过 `colcon` 构建，安装方法见 [colcon 安装说明](https://docs.ros.org/en/foxy/Tutorials/Beginner-Client-Libraries/Colcon-Tutorial.html)。

<a id="12-install-ros2"></a>
### 1.2 安装 ROS 2

按 [ROS 2 Humble 安装说明](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debians.html) 安装。上游建议安装完整桌面环境。

<a id="2-build--run-livox-ros-driver-2"></a>
## 2. 构建和运行 Livox ROS Driver 2

<a id="21-clone-livox-ros-driver-2-source-code"></a>
### 2.1 克隆Livox ROS 驱动 2 源代码 :

```shell
git clone https://github.com/Livox-SDK/livox_ros_driver2.git ws_livox/src/livox_ros_driver2
```

  **说明:**

  一定要在`[work_space]/src/`文件夹中复制源代码(如上所示),否则由于编译工具的限制而会出现编译错误.

<a id="22-build--install-the-livox-sdk2"></a>
### 2.2 构建并安装 Livox -SDK2

  **说明:**

   请遵循安装在 [Livox-SDK2/README.md](https://github.com/Livox-SDK/Livox-SDK2/blob/master/README.md)

<a id="23-build-the-livox-ros-driver-2"></a>
### 2.3 构建 Livox ROS 驱动2:

<a id="for-ros2-humble"></a>
#### 用于 ROS 2 Humble:
```shell
source /opt/ros/humble/setup.sh
colcon build --symlink-install --packages-select livox_ros_driver2
```

<a id="24-run-livox-ros-driver-2"></a>
### 2.4 运行 Livox ROS 驱动2:

<a id="for-ros2"></a>
#### 用于 ROS2:
```shell
source ../../install/setup.sh
ros2 launch livox_ros_driver2 [launch file]
```

 其中,

* **[启动文件]** : 是 ROS2  您想要使用的启动文件; 'launch_ROS2'文件夹包含若干启动示例,供您参考。

 为 HAP  LiDAR 启动 RViz 的示例是:

```shell
ros2 launch livox_ros_driver2 rviz_HAP_launch.py
```

<a id="3-launch-file-and-livox_ros_driver2-internal-parameter-configuration-instructions"></a>
## 3. 启动文件和 livox_ros_driver2 内部参数配置指令

<a id="31-launch-file-configuration-instructions"></a>
### 3.1  启动文件配置指令

启动文件在 `ws_livox/src/livox_ros_driver2/launch_ROS2` 目录中。不同的启动文件有不同的配置参数值,并用于不同的方案:

| 启动文件名称          | 说明                                                  |
| ------------------------- | ------------------------------------------------------------ |
| rviz_HAP_launch.py   | 连接到 HAP LiDAR 设备<br>发布点云2格式数据<br>自动装入 rviz |
| msg_HAP_launch.py     | 连接到 HAP LiDAR 设备<br>发布livox 定制点云数据|
| rviz_MID360_launch.py        | 连接到 MID360 LiDAR 设备<br>发布点云2格式数据 <br>自动装入 rviz|
| msg_MID360_launch.py          | 连接到 MID360 LiDAR 设备<br>发布livox 定制点云数据 |
| rviz_mixed.py    | 连接到 HAP 和 MID360 LiDAR 设备<br>发布点云2格式数据 <br>自动装入 rviz|

<a id="32-livox-ros-driver-2-internal-main-parameter-configuration-instructions"></a>
### 3.2  Livox ros driver 2 内部主要参数配置指令

 所有内部参数 Livox_ros_driver2 都在启动文件中。下面详细描述三种常用参数:

| 参数    | 详细说明                                         | 默认值 |
| ------------ | ------------------------------------------------------------ | ------- |
| publish_freq | 设定点云发布频率 <br>浮点数据类型,建议值 5.0, 10.0, 20.0, 50.0等。最大发布频率是 100.0 赫兹| 10.0    |
| multi_topic  |  如果 LiDAR 设备有一个独立的主题来发布点云数据<br>0 — 所有 LiDAR 设备都使用同一主题来发布点云数据<br>1 — 每个 LiDAR 设备都有自己的主题来发布点云数据 | 0       |
| xfer_format  | 设定点云格式<br>0 — Livox 点云2( PointXYZRTLT) 点云格式<br>1 -- Livox 定制的点云格式 | 0       |

  **说明:**

   本表未提及的其他参数,除非完全理解,否则不建议予以更改。

 &ensp; &ensp; &ensp; &ensp; * 数据源代码和代码**Livox_ros_driver2 点云数据详细说明:***

1. Livox pointcloud2 (PointXYZRTLT) 点云格式如下:

```c
float32 x               # X axis, unit:m
float32 y               # Y axis, unit:m
float32 z               # Z axis, unit:m
float32 intensity       # the value is reflectivity, 0.0~255.0
uint8   tag             # livox tag
uint8   line            # laser number in lidar
float64 timestamp       # Timestamp of point
```
  **说明:**

  帧中的点数可能不同,但每个点都提供了时间戳.

2. Livox 定制数据包格式如下:

```c
std_msgs/Header header     # ROS standard message header
uint64          timebase   # The time of first point
uint32          point_num  # Total number of pointclouds
uint8           lidar_id   # Lidar device id number
uint8[3]        rsvd       # Reserved use
CustomPoint[]   points     # Pointcloud data
```

 &ensp; &ensp; &ensp; 海关点云( Custompoint) 格式的上述定制数据包 :

```c
uint32  offset_time     # offset time relative to the base time
float32 x               # X axis, unit:m
float32 y               # Y axis, unit:m
float32 z               # Z axis, unit:m
uint8   reflectivity    # reflectivity, 0~255
uint8   tag             # livox tag
uint8   line            # laser number in lidar
```

<a id="4-lidar-config"></a>
## 4. LiDAR 配置

LiDAR配置(如ip,port,data type...等)可以通过一个json风格的配置文件设置. Config文件用于单  HAP ,Mid360和混合-LiDARs在"配置"文件夹中. 启动文件中的参数命名 *'  user_config_path * 表示这样的json文件路径.

1.  以下为 HAP LiDAR(位于 config/HAP_config.json ):

```json
{
  "lidar_summary_info" : {
    "lidar_type": 8  # protocol type index, please don't revise this value
  },
  "HAP": {
    "device_type" : "HAP",
    "lidar_ipaddr": "",
    "lidar_net_info" : {
      "cmd_data_port": 56000,  # command port
      "push_msg_port": 0,
      "point_data_port": 57000,
      "imu_data_port": 58000,
      "log_data_port": 59000
    },
    "host_net_info" : {
      "cmd_data_ip" : "192.168.1.5",  # host ip (it can be revised)
      "cmd_data_port": 56000,
      "push_msg_ip": "",
      "push_msg_port": 0,
      "point_data_ip": "192.168.1.5",  # host ip
      "point_data_port": 57000,
      "imu_data_ip" : "192.168.1.5",  # host ip
      "imu_data_port": 58000,
      "log_data_ip" : "",
      "log_data_port": 59000
    }
  },
  "lidar_configs" : [
    {
      "ip" : "192.168.1.100",  # ip of the LiDAR you want to config
      "pcl_data_type" : 1,
      "pattern_mode" : 0,
      "blind_spot_set" : 50,
      "extrinsic_parameter" : {
        "roll": 0.0,
        "pitch": 0.0,
        "yaw": 0.0,
        "x": 0,
        "y": 0,
        "z": 0
      }
    }
  ]
}
```

以上json文件中的参数属性如下表所示:

**LiDAR 配置参数**
| 参数                  | 类型    | 说明                                                  | 默认值         |
| :------------------------- | ------- | ------------------------------------------------------------ | --------------- |
| ip             | String  |  您想要配置的 LiDAR 的 IP | 192.168.1.100 |
| pcl_data_type             | Int | 选择要发送的点云数据的分辨率<br>1 — 笛卡尔坐标数据( 32 位)<br>2 — 笛卡尔坐标数据( 16 比特) <br>3 -- -- 球面坐标数据| 1           |
| pattern_mode                | Int     | 空间扫描图案<br>0 -- 非重复扫描模式<br>1 -- 重复扫描模式 <br>2 — 重复扫描模式( 低扫描率) | 0               |
| blind_spot_set (仅限 HAP (原始内容存档于2017-10-21). LiDAR).                 | Int     | 设置盲点<br>范围为50厘米至200厘米               | 50               |
| extrinsic_parameter |      | 设置外部参数<br> "滚""picth""yaw"的数据类型为浮点数. <br>  "x""y""z"的数据类型为英寸<br>               |

更多关于这个的信息 HAP 配置,请参见:
[HAP Config File Description](https://github.com/Livox-SDK/Livox-SDK2/wiki/hap-config-file-description)

2.  当连接多个 LiDARs 时, 在 "  lidar_configs  " 阵列中添加对应不同 LiDARs 的对象。 混合- LiDARs 配置文件内容的例子如下 :

```json
{
  "lidar_summary_info" : {
    "lidar_type": 8  # protocol type index, please don't revise this value
  },
  "HAP": {
    "lidar_net_info" : {  # HAP ports, please don't revise these values
      "cmd_data_port": 56000,  # HAP command port
      "push_msg_port": 0,
      "point_data_port": 57000,
      "imu_data_port": 58000,
      "log_data_port": 59000
    },
    "host_net_info" : {
      "cmd_data_ip" : "192.168.1.5",  # host ip
      "cmd_data_port": 56000,
      "push_msg_ip": "",
      "push_msg_port": 0,
      "point_data_ip": "192.168.1.5",  # host ip
      "point_data_port": 57000,
      "imu_data_ip" : "192.168.1.5",  # host ip
      "imu_data_port": 58000,
      "log_data_ip" : "",
      "log_data_port": 59000
    }
  },
  "MID360": {
    "lidar_net_info" : {  # Mid360 ports, please don't revise these values
      "cmd_data_port": 56100,  # Mid360 command port
      "push_msg_port": 56200,
      "point_data_port": 56300,
      "imu_data_port": 56400,
      "log_data_port": 56500
    },
    "host_net_info" : {
      "cmd_data_ip" : "192.168.1.5",  # host ip
      "cmd_data_port": 56101,
      "push_msg_ip": "192.168.1.5",  # host ip
      "push_msg_port": 56201,
      "point_data_ip": "192.168.1.5",  # host ip
      "point_data_port": 56301,
      "imu_data_ip" : "192.168.1.5",  # host ip
      "imu_data_port": 56401,
      "log_data_ip" : "",
      "log_data_port": 56501
    }
  },
  "lidar_configs" : [
    {
      "ip" : "192.168.1.100",  # ip of the HAP you want to config
      "pcl_data_type" : 1,
      "pattern_mode" : 0,
      "blind_spot_set" : 50,
      "extrinsic_parameter" : {
        "roll": 0.0,
        "pitch": 0.0,
        "yaw": 0.0,
        "x": 0,
        "y": 0,
        "z": 0
      }
    },
    {
      "ip" : "192.168.1.12",  # ip of the Mid360 you want to config
      "pcl_data_type" : 1,
      "pattern_mode" : 0,
      "extrinsic_parameter" : {
        "roll": 0.0,
        "pitch": 0.0,
        "yaw": 0.0,
        "x": 0,
        "y": 0,
        "z": 0
      }
    }
  ]
}
```
3.  当主机上的多个尼克斯连接到多个LiDARs时,您需要将对应不同LiDARs的对象添加到 lidar_configs 阵列中. 分别运行不同的luanch文件,下面是混合lidar配置文件内容的例子:

**MID360_config1 :**
```json
{
  "lidar_summary_info" : {
    "lidar_type": 8  # protocol type index，please don't revise this value
  },
    "MID360": {
        "lidar_net_info": {
            "cmd_data_port": 56100, # command port
            "push_msg_port": 56200, 
            "point_data_port": 56300,
            "imu_data_port": 56400,
            "log_data_port": 56500
        },
        "host_net_info": [
            {
                "lidar_ip": ["192.168.1.100"], # Lidar ip
                "host_ip": "192.168.1.5", # host ip
                "cmd_data_port": 56101,
                "push_msg_port": 56201,
                "point_data_port": 56301,
                "imu_data_port": 56401,
                "log_data_port": 56501
            }
        ]
    },
    "lidar_configs": [
        {
            "ip": "192.168.1.100", # ip of the LiDAR you want to config
            "pcl_data_type": 1,
            "pattern_mode": 0,
            "extrinsic_parameter": {
                "roll": 0.0,
                "pitch": 0.0,
                "yaw": 0.0,
                "x": 0,
                "y": 0,
                "z": 0
            }
        }
    ]
}
```
**MID360_config2 :**
```json
{
  "lidar_summary_info" : {
    "lidar_type": 8  # protocol type index，please don't revise this value
  },
    "MID360": {
        "lidar_net_info": {
            "cmd_data_port": 56100, # command port
            "push_msg_port": 56200, 
            "point_data_port": 56300,
            "imu_data_port": 56400,
            "log_data_port": 56500
        },
        "host_net_info": [
            {
                "lidar_ip": ["192.168.2.100"], # Lidar ip
                "host_ip": "192.168.2.5", # host ip
                "cmd_data_port": 56101,
                "push_msg_port": 56201,
                "point_data_port": 56301,
                "imu_data_port": 56401,
                "log_data_port": 56501
            }
        ]
    },
    "lidar_configs": [
        {
            "ip": "192.168.2.100", # ip of the LiDAR you want to config
            "pcl_data_type": 1,
            "pattern_mode": 0,
            "extrinsic_parameter": {
                "roll": 0.0,
                "pitch": 0.0,
                "yaw": 0.0,
                "x": 0,
                "y": 0,
                "z": 0
            }
        }
    ]
}
```
**Launch1:**
```
<launch>
    <!--user configure parameters for ros start-->
    <arg name="lvx_file_path" default="livox_test.lvx"/>
    <arg name="bd_list" default="100000000000000"/>
    <arg name="xfer_format" default="0"/>
    <arg name="multi_topic" default="1"/>
    <arg name="data_src" default="0"/>
    <arg name="publish_freq" default="10.0"/>
    <arg name="output_type" default="0"/>
    <arg name="rviz_enable" default="true"/>
    <arg name="rosbag_enable" default="false"/>
    <arg name="cmdline_arg" default="$(arg bd_list)"/>
    <arg name="msg_frame_id" default="livox_frame"/>
    <arg name="lidar_bag" default="true"/>
    <arg name="imu_bag" default="true"/>
    <!--user configure parameters for ros end--> 

    <param name="xfer_format" value="$(arg xfer_format)"/>
    <param name="multi_topic" value="$(arg multi_topic)"/>
    <param name="data_src" value="$(arg data_src)"/>
    <param name="publish_freq" type="double" value="$(arg publish_freq)"/>
    <param name="output_data_type" value="$(arg output_type)"/>
    <param name="cmdline_str" type="string" value="$(arg bd_list)"/>
    <param name="cmdline_file_path" type="string" value="$(arg lvx_file_path)"/>
    <param name="user_config_path" type="string" value="$(find livox_ros_driver2)/config/MID360_config1.json"/> # Mid360 MID360_config1 name
    <param name="frame_id" type="string" value="$(arg msg_frame_id)"/>
    <param name="enable_lidar_bag" type="bool" value="$(arg lidar_bag)"/>
    <param name="enable_imu_bag" type="bool" value="$(arg imu_bag)"/>

    <node name="livox_lidar_publisher1" pkg="livox_ros_driver2"
          type="livox_ros_driver2_node" required="true"
          output="screen" args="$(arg cmdline_arg)"/>

    <group if="$(arg rviz_enable)">
        <node name="livox_rviz" pkg="rviz" type="rviz" respawn="true"
                args="-d $(find livox_ros_driver2)/config/display_point_cloud_ROS1.rviz"/>
    </group>

    <group if="$(arg rosbag_enable)">
        <node pkg="rosbag" type="record" name="record" output="screen"
                args="-a"/>
    </group>

</launch>
```
**Launch2:**
```
<launch>
    <!--user configure parameters for ros start-->
    <arg name="lvx_file_path" default="livox_test.lvx"/>
    <arg name="bd_list" default="100000000000000"/>
    <arg name="xfer_format" default="0"/>
    <arg name="multi_topic" default="1"/>
    <arg name="data_src" default="0"/>
    <arg name="publish_freq" default="10.0"/>
    <arg name="output_type" default="0"/>
    <arg name="rviz_enable" default="true"/>
    <arg name="rosbag_enable" default="false"/>
    <arg name="cmdline_arg" default="$(arg bd_list)"/>
    <arg name="msg_frame_id" default="livox_frame"/>
    <arg name="lidar_bag" default="true"/>
    <arg name="imu_bag" default="true"/>
    <!--user configure parameters for ros end--> 

    <param name="xfer_format" value="$(arg xfer_format)"/>
    <param name="multi_topic" value="$(arg multi_topic)"/>
    <param name="data_src" value="$(arg data_src)"/>
    <param name="publish_freq" type="double" value="$(arg publish_freq)"/>
    <param name="output_data_type" value="$(arg output_type)"/>
    <param name="cmdline_str" type="string" value="$(arg bd_list)"/>
    <param name="cmdline_file_path" type="string" value="$(arg lvx_file_path)"/>
    <param name="user_config_path" type="string" value="$(find livox_ros_driver2)/config/MID360_config2.json"/> # Mid360 MID360_config2 name
    <param name="frame_id" type="string" value="$(arg msg_frame_id)"/>
    <param name="enable_lidar_bag" type="bool" value="$(arg lidar_bag)"/>
    <param name="enable_imu_bag" type="bool" value="$(arg imu_bag)"/>

    <node name="livox_lidar_publisher2" pkg="livox_ros_driver2"
          type="livox_ros_driver2_node" required="true"
          output="screen" args="$(arg cmdline_arg)"/>

    <group if="$(arg rviz_enable)">
        <node name="livox_rviz" pkg="rviz" type="rviz" respawn="true"
                args="-d $(find livox_ros_driver2)/config/display_point_cloud_ROS1.rviz"/>
    </group>

    <group if="$(arg rosbag_enable)">
        <node pkg="rosbag" type="record" name="record" output="screen"
                args="-a"/>
    </group>

</launch>

```

<a id="5-supported-lidar-list"></a>
## 5. 支持的LiDAR名单

* HAP
* Mid360
* (更多类型正在混合 很快... )

## 6. FAQ

<a id="61-launch-with-livox_lidar_rviz_haplaunch-but-no-point-cloud-display-on-the-grid"></a>
### 6.1 发射时加装" livox_lidar_rviz_HAP . 发射",但电网上没有点云显示?.

 请检查在 RViz "Display" 内设置的“ Global option - 固定框架” 字段。 设置字段值为“  livox_frame  ” , 并检查该字段的“ PointCloud2 ” 选项。

<a id="62-launch-with-command-ros2-launch-livox_lidar_rviz_hap_launchpy-but-cannot-open-shared-object-file-liblivox_sdk_sharedso-"></a>
### 6.2 带有指令"罗斯2"的发射 livox_lidar_rviz_HAP_launch.py"但无法打开共享对象文件"liblivox_sdk_shared.所以,"吗?

 请添加“/”usr/local/lib'到洞穴 LD_LIBRARY_PATH.

*  如果您想要添加到当前终端 :

  ```shell
  export LD_LIBRARY_PATH=${LD_LIBRARY_PATH}:/usr/local/lib
  ```

* 想要添加到当前用户中 :

  ```shell
  vim ~/.bashrc
  export LD_LIBRARY_PATH=${LD_LIBRARY_PATH}:/usr/local/lib
  source ~/.bashrc
  ```
