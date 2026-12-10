#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from rclpy.qos import QoSProfile, QoSHistoryPolicy, QoSReliabilityPolicy
import datetime  # 导入时间处理模块

class MicroROSPublisher(Node):
    """
    ROS 2节点类，订阅/发布String类型消息，日志包含实时时间戳，带心跳超时检测功能。
    Heart消息会实时发送但不记录到rs485_logs话题。
    """

    def __init__(self):
        super().__init__('rs485_interface_node')
        
        qos_profile = QoSProfile(
            depth=10,
            reliability=QoSReliabilityPolicy.RELIABLE,
            history=QoSHistoryPolicy.KEEP_LAST
        )
        
        # 发布者/订阅者初始化
        self.publisher_ = self.create_publisher(String, 'mcu_to_safe', qos_profile)
        self.subscription = self.create_subscription(
            String,
            'safe_to_mcu', 
            self.listener_callback,
            qos_profile
        )
        self.log_publisher_ = self.create_publisher(String, 'rs485_logs', qos_profile)
        
        # 心跳检测相关变量
        self.last_heartbeat_time = None  # 记录最后一次收到心跳的时间
        self.heartbeat_timeout = 3.0  # 心跳超时阈值(秒)
        self.heartbeat_alerted = False  # 标记是否已发出超时警报
        self.heartbeat_check_timer = self.create_timer(1.0, self.check_heartbeat)  # 每秒检查一次
        
        # 启动日志：添加实时时间
        current_time = self.get_current_time()
        self.get_logger().info(f'[{current_time}] RS485 Interface Node 已启动')
        self.get_logger().info(f'[{current_time}] 订阅话题: /safe_to_mcu (std_msgs/msg/String)')
        self.get_logger().info(f'[{current_time}] 发布话题: /mcu_to_safe (std_msgs/msg/String)')
        self.get_logger().info(f'[{current_time}] 日志话题: /rs485_logs (std_msgs/msg/String)')
        self.get_logger().info(f'[{current_time}] 心跳超时检测已启用，超时阈值: {self.heartbeat_timeout}秒')
        self.get_logger().info(f'[{current_time}] Heart消息将实时发送但不记录到rs485_logs话题')

    def get_current_time(self):
        """
        辅助函数：获取当前实时时间，格式为 [YYYY-MM-DD HH:MM:SS.毫秒]
        返回字符串类型的时间戳
        """
        now = datetime.datetime.now()
        return now.strftime("%Y-%m-%d %H:%M:%S") + f".{now.microsecond // 1000:03d}"
    
    def get_current_datetime(self):
        """获取当前datetime对象，用于时间计算"""
        return datetime.datetime.now()

    def check_heartbeat(self):
        """检查心跳是否超时，若超时则发出警报"""
        current_time = self.get_current_time()
        current_datetime = self.get_current_datetime()
        
        # 如果从未收到过心跳消息，不报警
        if self.last_heartbeat_time is None:
            return
            
        # 计算与最后一次心跳的时间差
        time_diff = (current_datetime - self.last_heartbeat_time).total_seconds()
        
        # 检查是否超时
        if time_diff > self.heartbeat_timeout:
            if not self.heartbeat_alerted:
                # 发送超时警报
                self.get_logger().error(f'[{current_time}] 心跳超时！已超过{self.heartbeat_timeout}秒未收到Heart消息')
                log_msg = String()
                log_msg.data = f'[{current_time}] 心跳超时！已超过{self.heartbeat_timeout}秒未收到Heart消息'
                self.log_publisher_.publish(log_msg)
                self.heartbeat_alerted = True
        else:
            # 心跳恢复正常
            if self.heartbeat_alerted:
                self.get_logger().info(f'[{current_time}] 心跳恢复正常')
                log_msg = String()
                log_msg.data = f'[{current_time}] 心跳恢复正常'
                self.log_publisher_.publish(log_msg)
                self.heartbeat_alerted = False

    def listener_callback(self, msg):
        """接收String消息，处理并发布带时间戳的日志"""
        publish_msg = String()
        log_msg = String()
        received_content = msg.data
        current_time = self.get_current_time()
        current_datetime = self.get_current_datetime()

        # 处理心跳消息：实时发送但不记录到rs485_logs
        if 'Heart' in received_content:
            self.last_heartbeat_time = current_datetime  # 更新最后心跳时间
            publish_msg.data = "Heart"
            self.publisher_.publish(publish_msg)  # 确保消息被实时发送
            self.get_logger().info(f'[{current_time}] 发布Heart消息')  # 仅在控制台简单记录
            return  # 不发布到rs485_logs话题

        # 处理其他消息类型（正常记录日志）
        if 'EMO1' in received_content:
            publish_msg.data = "EMO1"
            self.publisher_.publish(publish_msg)
            self.get_logger().info(f'[{current_time}] 发布消息: {publish_msg.data}')
            log_msg.data = f'[{current_time}] 收到EMO1，发布消息: {publish_msg.data}'
        elif 'EMO2' in received_content:
            publish_msg.data = "EMO2"
            self.publisher_.publish(publish_msg)
            self.get_logger().info(f'[{current_time}] 发布消息: {publish_msg.data}')
            log_msg.data = f'[{current_time}] 收到EMO2，发布消息: {publish_msg.data}'
        elif 'EMO3' in received_content:
            publish_msg.data = "EMO3"
            self.publisher_.publish(publish_msg)
            self.get_logger().info(f'[{current_time}] 发布消息: {publish_msg.data}')
            log_msg.data = f'[{current_time}] 收到EMO3，发布消息: {publish_msg.data}'
        elif 'Safe_Sensor_Front' in received_content:
            publish_msg.data = "Safe_Sensor_Front"
            self.publisher_.publish(publish_msg)
            self.get_logger().info(f'[{current_time}] 发布消息: {publish_msg.data}')
            log_msg.data = f'[{current_time}] 收到Safe_Sensor_Front，发布消息: {publish_msg.data}'
        elif 'Safe_Sensor_Back' in received_content:
            publish_msg.data = "Safe_Sensor_Back"
            self.publisher_.publish(publish_msg)
            self.get_logger().info(f'[{current_time}] 发布消息: {publish_msg.data}')
            log_msg.data = f'[{current_time}] 收到Safe_Sensor_Back，发布消息: {publish_msg.data}'
        elif 'Safe_Sensor_Left' in received_content:
            publish_msg.data = "Safe_Sensor_Left"
            self.publisher_.publish(publish_msg)
            self.get_logger().info(f'[{current_time}] 发布消息: {publish_msg.data}')
            log_msg.data = f'[{current_time}] 收到Safe_Sensor_Left，发布消息: {publish_msg.data}'
        elif 'Safe_Sensor_Right' in received_content:
            publish_msg.data = "Safe_Sensor_Right"
            self.publisher_.publish(publish_msg)
            self.get_logger().info(f'[{current_time}] 发布消息: {publish_msg.data}')
            log_msg.data = f'[{current_time}] 收到Safe_Sensor_Right，发布消息: {publish_msg.data}'
        else:
            # 非指定消息的日志
            self.get_logger().info(f'[{current_time}] 收到非指定消息: "{received_content}"')
            log_msg.data = f'[{current_time}] 收到非指定消息，不发布: {received_content}'

        # 发布带时间戳的日志到/rs485_logs话题（Heart消息不会执行到这里）
        self.log_publisher_.publish(log_msg)
        # 传递消息内容到process_message_type进行类型处理
        self.process_message_type(received_content, current_time)

    def process_message_type(self, message_content, current_time):
        """处理消息类型日志，包含实时时间戳"""
        if 'Safe_Sensor_Front' in message_content:
            self.get_logger().warn(f'[{current_time}] 前安全传感器触发: {message_content}')
        elif 'Safe_Sensor_Back' in message_content:
            self.get_logger().warn(f'[{current_time}] 后安全传感器触发: {message_content}')
        elif 'Safe_Sensor_Left' in message_content:
            self.get_logger().warn(f'[{current_time}] 左安全传感器触发: {message_content}')
        elif 'Safe_Sensor_Right' in message_content:
            self.get_logger().warn(f'[{current_time}] 右安全传感器触发: {message_content}')
        elif 'EMO1' in message_content:
            self.get_logger().error(f'[{current_time}] 急停按钮1触发: {message_content}')
        elif 'EMO2' in message_content:
            self.get_logger().error(f'[{current_time}] 急停按钮2触发: {message_content}')
        elif 'EMO3' in message_content:
            self.get_logger().error(f'[{current_time}] 急停按钮3触发: {message_content}')
        # Heart消息不会到达这里，不记录相关日志
        else:
            self.get_logger().info(f'[{current_time}] 未知类型消息: {message_content}')

def main(args=None):
    rclpy.init(args=args)
    # 主函数日志：添加时间
    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S") + f".{datetime.datetime.now().microsecond // 1000:03d}"
    domain_id = rclpy.get_default_context().get_domain_id()
    print(f'[{current_time}] 使用ROS域ID: {domain_id}')
    
    rs485_interface_publisher = MicroROSPublisher()
    
    try:
        rclpy.spin(rs485_interface_publisher)
    except KeyboardInterrupt:
        # 中断日志：添加时间
        current_time = rs485_interface_publisher.get_current_time()
        rs485_interface_publisher.get_logger().info(f'[{current_time}] 节点被用户中断')
    except Exception as e:
        # 错误日志：添加时间
        current_time = rs485_interface_publisher.get_current_time()
        rs485_interface_publisher.get_logger().error(f'[{current_time}] 节点发生错误: {str(e)}')
    finally:
        rs485_interface_publisher.destroy_node()
        #rclpy.shutdown()

if __name__ == '__main__':
    main()
