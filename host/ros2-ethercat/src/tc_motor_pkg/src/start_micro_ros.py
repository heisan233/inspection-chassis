#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import subprocess
import os
import time

def check_serial_port(port_path):
    return os.path.exists(port_path)

def run_micro_ros_agent():
    serial_port = "/dev/ttyUSB0"
    baud_rate = "115200"
    agent_path = "/home/forlinx/microros_ws/install/micro_ros_agent/lib/micro_ros_agent/micro_ros_agent"
    # agent_path="/userdata/ros2-ethercat/install/micro_ros_agent/lib/micro_ros_agent/micro_ros_agent"
    # 获取microros工作空间的安装目录
    microros_install_dir = "/home/forlinx/microros_ws/install"
    # microros_install_dir = "/userdata/ros2-ethercat/install"
    # 设置完整的环境变量
    env = os.environ.copy()
    
    # 添加所有必要的库路径到LD_LIBRARY_PATH
    lib_paths = []
    
    # 遍历install目录下的所有包，添加它们的lib目录
    for package in os.listdir(microros_install_dir):
        package_path = os.path.join(microros_install_dir, package)
        lib_path = os.path.join(package_path, "lib")
        if os.path.isdir(lib_path):
            lib_paths.append(lib_path)
    
    # 添加其他可能的库路径
    additional_paths = [
        "/usr/lib",
        "/usr/local/lib",
        "/lib",
        "/lib/aarch64-linux-gnu"  # 针对ARM64架构的路径
    ]
    
    # 合并所有库路径
    all_lib_paths = lib_paths + additional_paths
    ld_library_path = ":".join(all_lib_paths)
    
    if 'LD_LIBRARY_PATH' in env:
        env['LD_LIBRARY_PATH'] = ld_library_path + ":" + env['LD_LIBRARY_PATH']
    else:
        env['LD_LIBRARY_PATH'] = ld_library_path
    
    # 添加可执行文件路径到PATH
    bin_paths = []
    for package in os.listdir(microros_install_dir):
        package_path = os.path.join(microros_install_dir, package)
        bin_path = os.path.join(package_path, "bin")
        if os.path.isdir(bin_path):
            bin_paths.append(bin_path)
    
    path = ":".join(bin_paths)
    if 'PATH' in env:
        env['PATH'] = path + ":" + env['PATH']
    else:
        env['PATH'] = path
    
    print(f"LD_LIBRARY_PATH: {env['LD_LIBRARY_PATH']}")
    print(f"PATH: {env['PATH']}")
    
    if not os.path.isfile(agent_path):
        print(f"错误：未找到micro_ros_agent可执行文件 ({agent_path})")
        print("请检查:")
        print("  1. 是否已安装micro_ros_agent?")
        print("  2. 路径是否正确?")
        print("  3. 是否编译了microros工作空间?")
        return False

    # 首先检查库文件是否存在
    required_libs = [
        "libmicroxrcedds_agent.so.2.4",
        "libmicroxrcedds_agent.so",
        "libmicrocdr.so"
    ]
    
    lib_found = False
    for lib_path in lib_paths:
        for lib_name in required_libs:
            lib_file = os.path.join(lib_path, lib_name)
            if os.path.isfile(lib_file):
                print(f"找到库文件: {lib_file}")
                lib_found = True
    
    if not lib_found:
        print("警告：未找到必要的库文件，尝试继续运行...")
        print("请检查microros工作空间是否完整编译")

    max_attempts = 10
    for attempt in range(max_attempts):
        if check_serial_port(serial_port):
            print(f"成功找到串口设备 {serial_port}")
            break
        else:
            print(f"等待串口设备 {serial_port}... (尝试 {attempt+1}/{max_attempts})")
            time.sleep(1)
    else:
        print(f"错误：无法找到串口设备 {serial_port}")
        print("请检查:")
        print("  1. 开发板是否已通过USB连接?")
        print("  2. 尝试使用 'ls /dev/ttyUSB*' 或 'ls /dev/ttyACM*' 查看可用串口")
        return False

    command = [agent_path, "serial", "--dev", serial_port, "-b", baud_rate,"--rx-buffer", "131072"]
    print(f"执行命令: {' '.join(command)}")
    print("提示: 按下Ctrl+C可停止micro_ros_agent")
    
    try:
        # 使用修改后的环境变量执行命令
        return_code = subprocess.call(command, env=env)
        
        if return_code == 0:
            print("micro_ros_agent已正常退出")
            return True
        else:
            print(f"micro_ros_agent异常退出，返回值: {return_code}")
            print("可能的解决方案:")
            print("  1. 检查microros工作空间是否完整编译")
            print("  2. 尝试重新编译microros工作空间")
            print("  3. 检查串口设备权限，可能需要sudo权限")
            return False
            
    except KeyboardInterrupt:
        print("\n程序已被用户中断")
        return True
    except Exception as e:
        print(f"执行过程中发生错误: {str(e)}")
        return False

if __name__ == "__main__":
    run_micro_ros_agent()
