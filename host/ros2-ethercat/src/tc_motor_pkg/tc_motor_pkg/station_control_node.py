#!/usr/bin/env python3
"""
站点控制节点 - 修复版（解决命令大小不匹配问题）
"""
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float64MultiArray, String, Bool, Int32
from sensor_msgs.msg import JointState
import time
import math
from enum import Enum, auto
import sys

class StationControlState(Enum):
    """站点控制状态"""
    IDLE = auto()           # 空闲状态，等待站号输入
    MOVING_TO_STATION = auto()  # 运动到目标站点
    WAITING_FOR_CAMERA = auto() # 等待相机拍照完成
    RETURNING_HOME = auto()     # 返回初始位置
    ERROR = auto()          # 错误状态

class FixedStationControlNode(Node):
    def __init__(self):
        super().__init__('station_control_node')
        
        # 站点配置 - 10个站点对应的位置（单位：米）
        # 站点0: 初始位置 -0.6m
        self.stations = {
            0: -0.6,    # 初始位置
            1: -0.5,    # 站点1
            2: -0.4,    # 站点2
            3: -0.3,    # 站点3
            4: -0.2,    # 站点4
            5: -0.1,    # 站点5
            6: 0.0,     # 站点6
            7: 0.1,     # 站点7
            8: 0.2,     # 站点8
            9: 0.3      # 站点9
        }
        
        # 位置控制发布者 - 只发布一个关节的位置
        self.pub_position = self.create_publisher(
            Float64MultiArray, 
            '/position_controller/commands', 
            10
        )
        
        # 状态发布者
        self.pub_status = self.create_publisher(
            String,
            '/station_control/status',
            10
        )
        
        # 订阅关节状态
        self.joint_state_sub = self.create_subscription(
            JointState,
            '/joint_states',
            self.joint_state_callback,
            10
        )
        
        # 订阅站号命令
        self.station_sub = self.create_subscription(
            Int32,
            '/station_control/station_command',
            self.station_command_callback,
            10
        )
        
        # 订阅相机拍照完成信号
        self.camera_done_sub = self.create_subscription(
            Bool,
            '/camera/done',
            self.camera_done_callback,
            10
        )
        
        # 控制参数
        self.current_station = 0      # 当前站点（初始为0）
        self.target_station = 0       # 目标站点
        self.current_position = 0.0   # 当前位置
        self.target_position = -0.6   # 目标位置
        self.position_tolerance = 0.005  # 位置容差（5mm）
        
        # 控制状态
        self.control_state = StationControlState.IDLE
        self.moving_start_time = 0.0
        self.motion_timeout = 30.0  # 运动超时时间（秒）
        
        # 安全限制
        self.position_limit_min = -1.1  # 位置下限
        self.position_limit_max = 0.3   # 位置上限
        
        # 相机相关
        self.waiting_for_camera = False
        self.camera_timeout = 10.0  # 相机拍照超时（秒）
        self.camera_wait_start_time = 0.0
        
        # 创建定时器用于状态更新和超时检查
        self.create_timer(0.1, self.update_state)  # 100ms更新一次
        
        self.get_logger().info("修复版站点控制节点已启动")
        self.get_logger().info(f"初始位置: {self.stations[0]:.3f}m")
        self.publish_status("IDLE", "系统就绪，等待站号命令")
    
    def joint_state_callback(self, msg):
        """关节状态回调"""
        try:
            # 查找 joint_1 的索引
            idx = msg.name.index('joint_1')
            self.current_position = msg.position[idx]
            
            # 检查是否到达目标位置
            if self.control_state == StationControlState.MOVING_TO_STATION:
                position_error = abs(self.target_position - self.current_position)
                if position_error < self.position_tolerance:
                    self.on_arrived_at_station()
            
            elif self.control_state == StationControlState.RETURNING_HOME:
                position_error = abs(self.stations[0] - self.current_position)
                if position_error < self.position_tolerance:
                    self.on_arrived_home()
                    
        except ValueError:
            pass
    
    def station_command_callback(self, msg):
        """站号命令回调"""
        station = msg.data
        
        if station not in self.stations:
            self.get_logger().error(f"无效的站号: {station}，有效站号: 0-9")
            self.publish_status("ERROR", f"无效站号: {station}")
            return
        
        if self.control_state != StationControlState.IDLE:
            self.get_logger().warn(f"系统忙碌中，当前状态: {self.control_state.name}")
            self.publish_status("BUSY", f"无法处理站号 {station}，系统忙碌")
            return
        
        self.target_station = station
        self.target_position = self.stations[station]
        
        self.get_logger().info(f"收到站号命令: {station} -> 目标位置: {self.target_position:.3f}m")
        
        # 开始运动到目标站点
        self.move_to_station()
    
    def camera_done_callback(self, msg):
        """相机拍照完成回调"""
        if msg.data and self.control_state == StationControlState.WAITING_FOR_CAMERA:
            self.get_logger().info("收到相机拍照完成信号，开始返回初始位置")
            self.publish_status("CAMERA_DONE", "拍照完成，返回初始位置")
            self.return_to_home()
    
    def move_to_station(self):
        """运动到目标站点"""
        # 检查位置限制
        if self.target_position < self.position_limit_min or self.target_position > self.position_limit_max:
            self.get_logger().error(f"目标位置 {self.target_position:.3f}m 超出限制范围 [{self.position_limit_min}, {self.position_limit_max}]")
            self.publish_status("ERROR", "目标位置超出限制")
            self.control_state = StationControlState.ERROR
            return
        
        # 发布位置指令 - 只发送一个关节的位置
        self.publish_position_command(self.target_position)
        
        # 更新状态
        self.control_state = StationControlState.MOVING_TO_STATION
        self.moving_start_time = time.time()
        
        status_msg = f"运动到站点 {self.target_station} (位置: {self.target_position:.3f}m)"
        self.get_logger().info(status_msg)
        self.publish_status("MOVING", status_msg)
    
    def on_arrived_at_station(self):
        """到达目标站点"""
        self.get_logger().info(f"到达站点 {self.target_station}，等待相机拍照...")
        
        # 更新状态
        self.control_state = StationControlState.WAITING_FOR_CAMERA
        self.waiting_for_camera = True
        self.camera_wait_start_time = time.time()
        self.current_station = self.target_station
        
        status_msg = f"到达站点 {self.target_station}，等待相机拍照完成"
        self.publish_status("WAITING_CAMERA", status_msg)
        
        # 触发相机拍照（在实际应用中连接真实相机）
        self.trigger_camera()
    
    def trigger_camera(self):
        """触发相机拍照"""
        self.get_logger().info("触发相机拍照...")
        # 在实际应用中，这里应该发布相机触发命令
    
    def return_to_home(self):
        """返回初始位置（站点0）"""
        self.get_logger().info("返回初始位置（站点0）...")
        
        # 设置目标为初始位置
        self.target_position = self.stations[0]
        
        # 发布位置指令
        self.publish_position_command(self.target_position)
        
        # 更新状态
        self.control_state = StationControlState.RETURNING_HOME
        self.moving_start_time = time.time()
        
        self.publish_status("RETURNING_HOME", "返回初始位置")
    
    def on_arrived_home(self):
        """到达初始位置"""
        self.get_logger().info("到达初始位置（站点0）")
        
        # 更新状态
        self.control_state = StationControlState.IDLE
        self.current_station = 0
        
        self.publish_status("IDLE", "返回初始位置完成，等待下一个站号命令")
    
    def publish_position_command(self, position):
        """发布位置指令 - 只发送一个关节的位置"""
        try:
            msg = Float64MultiArray()
            # 关键修复：只发送一个关节的位置，不是三个
            msg.data = [position]  # 只发送一个值
            self.pub_position.publish(msg)
            
            self.get_logger().debug(f"发布位置指令: {position:.3f}m")
        except Exception as e:
            self.get_logger().error(f"发布位置指令失败: {e}")
    
    def publish_status(self, status_code, message):
        """发布状态消息"""
        try:
            msg = String()
            msg.data = f"{status_code}:{message}"
            self.pub_status.publish(msg)
        except Exception as e:
            self.get_logger().error(f"发布状态消息失败: {e}")
    
    def update_state(self):
        """状态更新和超时检查"""
        current_time = time.time()
        
        # 检查运动超时
        if self.control_state == StationControlState.MOVING_TO_STATION:
            if current_time - self.moving_start_time > self.motion_timeout:
                self.get_logger().error(f"运动到站点 {self.target_station} 超时")
                self.publish_status("ERROR", "运动超时")
                self.control_state = StationControlState.ERROR
        
        # 检查相机等待超时
        elif self.control_state == StationControlState.WAITING_FOR_CAMERA:
            if current_time - self.camera_wait_start_time > self.camera_timeout:
                self.get_logger().warn("相机拍照等待超时，自动返回初始位置")
                self.publish_status("WARNING", "相机拍照超时，自动返回")
                self.return_to_home()
        
        # 检查返回超时
        elif self.control_state == StationControlState.RETURNING_HOME:
            if current_time - self.moving_start_time > self.motion_timeout:
                self.get_logger().error("返回初始位置超时")
                self.publish_status("ERROR", "返回初始位置超时")
                self.control_state = StationControlState.ERROR
    
    def destroy_node(self):
        """重写销毁节点方法，避免重复shutdown"""
        try:
            self.get_logger().info("站点控制节点正在关闭...")
            super().destroy_node()
        except Exception as e:
            self.get_logger().warning(f"销毁节点时出现警告: {e}")

def main():
    """主函数 - 修复重复shutdown问题"""
    rclpy.init(args=None)
    node = FixedStationControlNode()
    
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.get_logger().info("收到键盘中断信号")
    except Exception as e:
        node.get_logger().error(f"程序运行错误: {e}")
    finally:
        # 先销毁节点
        try:
            node.destroy_node()
        except Exception as e:
            print(f"销毁节点时出错: {e}")
        
        # 最后调用一次shutdown
        try:
            rclpy.shutdown()
        except Exception as e:
            # 忽略"already called"错误
            if "already called" not in str(e):
                print(f"关闭rclpy时出错: {e}")

if __name__ == '__main__':
    main()