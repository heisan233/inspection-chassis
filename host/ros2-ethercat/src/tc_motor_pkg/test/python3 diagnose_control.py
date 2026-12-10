#!/usr/bin/env python3
"""
诊断脚本 - 检查 ros2_control_node 崩溃原因
"""
import subprocess
import time
import os
import signal

def check_system():
    """检查系统状态"""
    print("="*60)
    print("ROS2 控制系统诊断工具")
    print("="*60)
    
    # 1. 检查 ROS2 环境
    print("\n1. 检查ROS2环境...")
    try:
        result = subprocess.run("ros2 doctor", shell=True, capture_output=True, text=True)
        print("ros2 doctor 输出:")
        print(result.stdout[:500])  # 只显示前500字符
        if result.stderr:
            print("错误信息:", result.stderr[:200])
    except Exception as e:
        print(f"运行 ros2 doctor 时出错: {e}")
    
    # 2. 检查控制器配置文件
    print("\n2. 检查控制器配置文件...")
    config_path = os.path.expanduser("~/wangpeng/ros2-ethercat/install/tc_motor_pkg/share/tc_motor_pkg/config/controllers.yaml")
    
    if os.path.exists(config_path):
        print(f"配置文件存在: {config_path}")
        try:
            with open(config_path, 'r') as f:
                content = f.read()
                print("配置文件内容（前300字符）:")
                print(content[:300])
        except Exception as e:
            print(f"读取配置文件时出错: {e}")
    else:
        print(f"配置文件不存在: {config_path}")
        # 查找可能的其他位置
        print("在其他位置查找配置文件...")
        search_paths = [
            "~/wangpeng/ros2-ethercat/src/tc_motor_pkg/config",
            "~/wangpeng/ros2-ethercat/install/tc_motor_pkg/share/tc_motor_pkg/config",
            "/opt/ros/humble/share/tc_motor_pkg/config"
        ]
        for path in search_paths:
            expanded = os.path.expanduser(path)
            if os.path.exists(os.path.join(expanded, "controllers.yaml")):
                print(f"找到配置文件在: {expanded}/controllers.yaml")
                break
    
    # 3. 检查EtherCAT状态
    print("\n3. 检查EtherCAT状态...")
    try:
        result = subprocess.run("sudo ethercat master 2>&1", shell=True, capture_output=True, text=True)
        print("EtherCAT状态:")
        print(result.stdout[:200])
        if result.stderr:
            print("错误:", result.stderr[:100])
    except Exception as e:
        print(f"检查EtherCAT时出错: {e}")
    
    # 4. 检查ROS2节点
    print("\n4. 检查ROS2节点状态...")
    try:
        result = subprocess.run("ros2 node list", shell=True, capture_output=True, text=True)
        print("当前运行的节点:")
        print(result.stdout if result.stdout else "无")
    except Exception as e:
        print(f"检查节点时出错: {e}")
    
    # 5. 检查ROS2服务
    print("\n5. 检查ROS2服务状态...")
    try:
        result = subprocess.run("ros2 service list | grep -i control", shell=True, capture_output=True, text=True)
        print("控制相关服务:")
        print(result.stdout if result.stdout else "无")
    except Exception as e:
        print(f"检查服务时出错: {e}")
    
    # 6. 检查进程
    print("\n6. 检查相关进程...")
    processes = ["ros2_control_node", "controller_manager", "ethercat"]
    for proc in processes:
        result = subprocess.run(f"pgrep -af {proc}", shell=True, capture_output=True, text=True)
        if result.stdout:
            print(f"{proc} 进程:")
            print(result.stdout)
        else:
            print(f"{proc}: 未运行")
    
    print("\n诊断完成!")
    print("="*60)

if __name__ == "__main__":
    check_system()