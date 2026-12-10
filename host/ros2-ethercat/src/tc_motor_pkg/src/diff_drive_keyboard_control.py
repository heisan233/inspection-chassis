#!/usr/bin/env python3
# 差速模式键盘控制程序（非规范模式·优化终端输出）
import rclpy
from rclpy.node import Node
from geometry_msgs.msg import TwistStamped
import sys
import select
import tty
import termios
from datetime import datetime  # 用于日志时间格式化（可选）

class DiffDriveKeyboardControl(Node):
    def __init__(self):
        super().__init__('diff_drive_velocity_control')
        
        # 1. 底盘参数与运动状态（保留不变）
        self.wheel_base = 0.4585          # 轮距（米）
        self.linear_vel = 0.0          # 线速度（m/s）
        self.angular_vel = 0.0         # 角速度（rad/s）
        self.max_linear = 1.0          # 最大线速度
        self.max_angular = 1.0         # 最大角速度
        self.linear_step = 0.01         # 线速度步长
        self.angular_step = 0.01        # 角速度步长
        
        # 2. 发布器（保留不变）
        self.velocity_pub = self.create_publisher(
            TwistStamped,
            # '/diffbot_base_controller/cmd_vel',
            '/cmd_vel_stamped',
            10
        )
        # max_position="3.14" 
        # min_position="-3.14"
        # 3. 终端非规范模式配置（保留不变）
        self.terminal_raw_settings = termios.tcgetattr(sys.stdin)
        tty.setraw(sys.stdin.fileno())
        
        # -------------------------- 优化1：日志频率控制 --------------------------
        self.last_log_time = self.get_clock().now().nanoseconds / 1e9  # 记录上次日志时间
        self.log_interval = 1.0  # 日志输出间隔（1秒1次，避免刷屏）
        
        # 4. 定时器（保留不变）
        self.cmd_timer = self.create_timer(0.1, self.publish_continuous_cmd)
        
        self.print_instructions()  # 打印控制说明

    def publish_continuous_cmd(self):
        """持续发布指令（保留不变）"""
        self.update_velocities()

    def print_instructions(self):
        """优化：用ROS日志打印说明（避免print与日志混用）"""
        self.get_logger().info("="*60)
        self.get_logger().info("差速底盘键盘控制（非规范模式·TwistStamped）")
        self.get_logger().info("="*60)
        self.get_logger().info("  [w]: 前进加速（线速度 +0.1 m/s） | [s]: 后退加速（线速度 -0.1 m/s）")
        self.get_logger().info("  [a]: 左转加速（角速度 +0.1 rad/s） | [d]: 右转加速（角速度 -0.1 rad/s）")
        self.get_logger().info("  [x]: 紧急停止（速度归0） | [q]: 退出程序")
        self.get_logger().info("="*60)
        # 首次打印状态
        self.print_current_status()

    def print_current_status(self):
        """优化2：固定格式打印状态（用ROS info日志，字段对齐）"""
        # 格式说明：
        # - 线速度占6字符（含小数点后2位），右对齐
        # - 角速度占6字符（含小数点后2位），右对齐
        status_msg = (
            f"当前状态 | 线速度: {self.linear_vel:6.2f} m/s "
            f"| 角速度: {self.angular_vel:6.2f} rad/s "
            f"| 按 q 退出"
        )
        self.get_logger().info(status_msg)

    def update_velocities(self):
        """优化3：控制日志频率，避免频繁输出"""
        # 1. 发布TwistStamped消息（保留不变）
        twist_stamped_msg = TwistStamped()
        twist_stamped_msg.header.stamp = self.get_clock().now().to_msg()
        twist_stamped_msg.header.frame_id = "base_link"
        twist_stamped_msg.twist.linear.x = self.linear_vel
        twist_stamped_msg.twist.angular.z = self.angular_vel
        self.velocity_pub.publish(twist_stamped_msg)
        
        # 2. 日志频率控制：仅当速度非零且间隔超过1秒时打印
        current_time = self.get_clock().now().nanoseconds / 1e9
        if (self.linear_vel != 0.0 or self.angular_vel != 0.0) and (current_time - self.last_log_time >= self.log_interval):
            # 固定格式打印发布日志（字段对齐）
            pub_msg = (
                f"发布 /cmd_vel | 线速: {self.linear_vel:6.2f} m/s "
                f"| 角速: {self.angular_vel:6.2f} rad/s "
                f"| 坐标系: base_link"
            )
            self.get_logger().info(pub_msg)
            self.last_log_time = current_time  # 更新上次日志时间

    def get_key(self):
        """保留不变：非规范模式读取按键"""
        try:
            if select.select([sys.stdin], [], [], 0.1)[0]:
                key = sys.stdin.read(1)
                if ord(key) == 3:  # Ctrl+C
                    return 'q'
                elif ord(key) == 127:  # 退格键（忽略）
                    return None
                return key
            return None
        except Exception as e:
            self.get_logger().error(f"按键读取错误: {str(e)}")
            return None

    def run(self):
        """优化4：无效按键用warn级别，避免打乱info日志对齐"""
        try:
            while rclpy.ok():
                key = self.get_key()
                if key:
                    velocity_changed = False
                    # 按键逻辑（保留不变）
                    if key == 'w':
                        self.linear_vel = min(self.linear_vel + self.linear_step, self.max_linear)
                        velocity_changed = True
                    elif key == 's':
                        self.linear_vel = max(self.linear_vel - self.linear_step, -self.max_linear)
                        velocity_changed = True
                    elif key == 'a':
                        self.angular_vel = min(self.angular_vel + self.angular_step, self.max_angular)
                        velocity_changed = True
                    elif key == 'd':
                        self.angular_vel = max(self.angular_vel - self.angular_step, -self.max_angular)
                        velocity_changed = True
                    elif key == 'x':
                        self.linear_vel = 0.0
                        self.angular_vel = 0.0
                        velocity_changed = True
                    elif key == 'q':
                        break
                    # 优化：无效按键用warn级别（颜色区分，不打乱info对齐）
                    else:
                        self.get_logger().warn(f"无效按键: '{key}' | 仅支持 w/s/a/d/x/q")
                        continue
                    
                    # 仅速度变化时更新状态（避免重复打印）
                    if velocity_changed:
                        self.print_current_status()
                
                rclpy.spin_once(self, timeout_sec=0.1)
        
        except Exception as e:
            self.get_logger().error(f"程序异常: {str(e)}")
            self.linear_vel = 0.0
            self.angular_vel = 0.0
            self.update_velocities()
        
        finally:
            # 恢复终端（保留不变）
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.terminal_raw_settings)
            self.get_logger().info("\n程序退出，终端已恢复正常")

    def destroy_node(self):
        """保留不变：恢复终端+发布停止指令"""
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.terminal_raw_settings)
        self.linear_vel = 0.0
        self.angular_vel = 0.0
        self.update_velocities()
        super().destroy_node()

def main():
    rclpy.init(args=sys.argv)
    node = DiffDriveKeyboardControl()
    try:
        node.run()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()