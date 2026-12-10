# 机器人导航与控制系统

摄像头ip:192.168.192.19
jetson ip(连接随身WIFI的IP):192.168.0.160

## 项目结构

```
├── 2.yaml                      // 点位采集文件，point.py 保存的点位会存储于此
├── alarm_param.yaml           // 电量过低告警配置文件
├── alarm.py                   // 电量过低单程序测试
├── api.py                     // 电池、底盘、升降单程序测试
├── camera.py                  // 海康威视摄像头实时画面显示
├── control_gpio.py            // Jetson 主机 GPIO 控制单程序测试
├── env                        // 虚拟环境
├── inspection_task.py         // 巡检融合代码，包括视觉和导航
├── jetson-gpio                // NVIDIA GPIO 控制源代码
├── logs                       // 测试日志
├── motion.py                  // 导航代码，从巡检点 1 到点 10 依次导航并升降云台
├── navigate_points.py         // 导航测试
├── navigation_param.yaml      // inspection_task.py 对应的导航点位配置
├── nav_param.yaml             // motion.py 对应的导航点位、升降高度和云台预置点配置
├── Orin_Jetson_Series_Pinmux_Config_Template-v2.1.xlsm  // AGX 引脚数据手册
├── point.py                   // 采集机器人当前点位，启动导航后运行，按空格键保存点位
├── __pycache__
├── robot_control.py           // 机器人整体控制，用于遥控和电量检测，包含云台自检功能
├── robot_dashboard.html       // FastAPI UI 展示对应 test_robot_control.py
├── temp_photos                // 摄像头拍照存储目录
├── test_nav.py                // 导航测试
├── test_robot_control.py      // 机器人整体控制测试
```

## 各文件功能说明

### 导航相关
- **motion.py**: 主要导航代码，可按顺序执行所有导航点，也可指定单个点位导航
  - 用法：`python motion.py --point point2`  // 直接导航到 point2
- **point.py**: 采集机器人当前点位，按空格键保存
- **nav_param.yaml**: motion.py 的配置文件，存储导航点位、升降高度和云台预置点
- **navigation_param.yaml**: inspection_task.py 的导航点位配置
- **2.yaml**: point.py 保存的点位文件

### 控制相关
- **robot_control.py**: 机器人整体控制，包含底盘、升降机控制、LED 控制和云台自检
- **alarm.py**: 电量过低告警测试
- **alarm_param.yaml**: 电量告警配置文件
- **camera.py**: 摄像头控制，实时画面显示和拍照

### 测试文件
- **api.py**: 电池、底盘、升降单程序测试
- **control_gpio.py**: GPIO 控制测试
- **test_nav.py**: 导航测试
- **test_robot_control.py**: 机器人控制测试

## 导航启动步骤

1. **启动导航系统**
   ```bash
   cd /home/wangpeng/ros2_navigation
   source ./install/setup.bash
   ros2 launch bringup navigation2.launch.py
   ```

2. **启动机器人控制**
   ```bash
   cd /home/hkc/mo
   python robot_control.py
   ```

3. **访问控制界面**
   - 打开浏览器，访问 `http://<机器人IP>:8000/robot/dashboard`

4. **点位采集**
   - 在导航系统启动后，运行 `python point.py`
   - 按空格键保存当前机器人点位到 2.yaml

5. **执行巡检任务**
   - 运行 `python motion.py` 执行完整巡检
   - 或运行 `python motion.py --point <点位名称>` 执行单个点位导航

## 故障排查

### 电机控制问题
如果升降和底盘电机（轮子）无法控制，请执行以下操作：

1. **重启电机服务**
   ```bash
   sudo systemctl restart ros2-tc-motor.service
   ```

2. **急停按钮操作**
   - 按下急停按钮
   - 等待 5 秒后将急停按钮扭起

## 云台自检

在控制界面的"云台控制"面板中，点击"云台自检"按钮即可执行云台自检操作，系统会向串口发送自检命令并显示执行结果。

## 摄像头使用

- 运行 `python camera.py` 启动摄像头服务
- 在控制界面中查看实时画面
- 点击拍照按钮保存照片到 `temp_photos` 目录
