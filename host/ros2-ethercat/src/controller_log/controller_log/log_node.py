#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
import datetime
import os
from nav_msgs.msg import Odometry          # 新增：导入里程计消息
from sensor_msgs.msg import JointState    # 新增：导入关节状态消息
from geometry_msgs.msg import TwistStamped       # 新增：导入速度消息

class LogRecorder(Node):
    """日志记录节点：记录话题消息到文件，支持容量限制和自动清理"""
    
    def __init__(self):
        super().__init__('controller_log_node')  # 节点名controller_log_node
        
        # 日志文件夹配置（~/ros2_controller_logs，避免与其他日志混淆）
        self.log_dir = os.path.expanduser('~/ros2_controller_logs')
        # self.log_dir = os.path.expanduser('/userdata/ros2_controller_logs')
        if not os.path.exists(self.log_dir):
            os.makedirs(self.log_dir)
        
        # 日志文件按日期命名（如2025-10-16.log）
        self.log_filename = datetime.datetime.now().strftime("%Y-%m-%d.log")
        self.log_file_path = os.path.join(self.log_dir, self.log_filename)
        
        # 日志最大容量（10MB，可修改）
        self.max_log_size = 10 * 1024 * 1024  # 10*1024*1024字节=10MB
        
        # 需要订阅的话题（后续添加新话题直接在这里加行）
        self.topics = [
            ('/mcu_to_safe', String, 'MCU发送'),
            ('/safe_to_mcu', String, 'MCU接收'),
            ('/alarm', String, '报警信息'),
            ('/odom', Odometry, '里程计数据'),
            ('/cmd_vel_stamped', TwistStamped, '速度订阅数据'),
        ]
        
        # 订阅所有话题
        self.subscribers = []
        for topic_name, msg_type, prefix in self.topics:
            sub = self.create_subscription(
                msg_type,
                topic_name,
                 # 新增传递消息类型 mt=msg_type
                 lambda msg, p=prefix, t=topic_name, mt=msg_type: self.log_callback(msg, p, t, mt),
                 10
                 )
            self.subscribers.append(sub)
        
        # 启动提示
        self.get_logger().info(f"控制器日志节点启动！日志文件：{self.log_file_path}")
        self.get_logger().info(f"日志最大容量：{self.max_log_size/1024/1024:.1f}MB")

    # 获取当前时间（精确到毫秒）
    def get_current_time(self):
        now = datetime.datetime.now()
        return now.strftime("%Y-%m-%d %H:%M:%S") + f".{now.microsecond//1000:03d}"

    # 检查日志大小，超过限制则清理
    def check_and_clean_log(self):
        if not os.path.exists(self.log_file_path):
            return
        
        file_size = os.path.getsize(self.log_file_path)
        if file_size > self.max_log_size:
            self.get_logger().warn(f"日志超过{self.max_log_size/1024/1024:.1f}MB，开始清理...")
            
            with open(self.log_file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            # 保留最后10%的内容（至少10行）
            keep_lines = max(int(len(lines)*0.1), 10)
            new_lines = lines[-keep_lines:]
            
            with open(self.log_file_path, 'w', encoding='utf-8') as f:
                f.writelines(new_lines)
            
            self.get_logger().info(f"清理完成，保留最后{keep_lines}行")

 # 4. 新增：根据消息类型格式化日志内容（不同消息结构不同）
    def format_message(self, msg, msg_type):
        """根据消息类型提取关键信息（避免日志冗余）"""
        if msg_type == String:
            return msg.data  # String消息直接取data
        
        elif msg_type == JointState:
            # 关节状态：提取关节名称和位置
            return f"关节名称: {msg.name}, 位置: {[round(p, 4) for p in msg.position]}"
        
        elif msg_type == Odometry:
            # 里程计：提取位置(x,y)和姿态(yaw)
            x = round(msg.pose.pose.position.x, 4)
            y = round(msg.pose.pose.position.y, 4)
            yaw = round(msg.pose.pose.orientation.z, 4)  # 简化：取z轴姿态
            return f"位置: ({x}, {y}), 姿态: {yaw}"
        
        elif msg_type == TwistStamped:
            # 速度指令（TwistStamped类型）：线速度和角速度（嵌套在twist字段中）
            linear = round(msg.twist.linear.x, 4)
            angular = round(msg.twist.angular.z, 4)
            return f"线速度: {linear}m/s, 角速度: {angular}rad/s"
        
        # elif msg_type == JointTrajectoryControllerState:
        #     # 控制器状态：当前位置和目标位置
        #     current_pos = [round(p, 4) for p in msg.actual.positions]
        #     target_pos = [round(p, 4) for p in msg.desired.positions]
        #     return f"当前位置: {current_pos}, 目标位置: {target_pos}"
        
        else:
            return f"未定义格式的消息: {str(msg)[:100]}"  # 其他消息取前100字符

    # 处理收到的消息并写入日志
    def log_callback(self, msg, log_prefix, topic_name, msg_type):
        current_time = self.get_current_time()
        formatted_msg = self.format_message(msg, msg_type)
        log_content = f"[{current_time}] {log_prefix}（{topic_name}）：{formatted_msg}"
        
        self.check_and_clean_log()  # 先检查大小
        
        # 写入日志文件
        try:
            with open(self.log_file_path, 'a', encoding='utf-8') as f:
                f.write(log_content + '\n')
        except Exception as e:
            self.get_logger().error(f"写入日志失败：{str(e)}")
        
        # 控制台输出
        # self.get_logger().info(log_content)

# 主函数
def main(args=None):
    rclpy.init(args=args)
    log_node = LogRecorder()
    try:
        rclpy.spin(log_node)
    except KeyboardInterrupt:
        log_node.get_logger().info("用户中断，日志节点停止")
    finally:
        log_node.destroy_node()
        #rclpy.shutdown()

if __name__ == '__main__':
    main()
