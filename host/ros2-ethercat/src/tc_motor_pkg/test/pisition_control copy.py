#!/usr/bin/env python3
"""
单轴位置控制 - 基于现有话题的简化版
使用现有话题：/position_controller/commands 和 /joint_states
"""
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float64MultiArray
from sensor_msgs.msg import JointState
import sys
import select
import tty
import termios
import time
import math

class SimplePositionControl(Node):
    def __init__(self):
        super().__init__('simple_position_control')
        
        # 位置发布者
        self.pub_pos = self.create_publisher(
            Float64MultiArray, 
            '/position_controller/commands', 
            10
        )
        
        # 订阅关节状态
        self.joint_state_sub = self.create_subscription(
            JointState,
            '/joint_states',
            self.joint_state_callback,
            10
        )
        
        # 控制参数
        self.target_pos = 0.0      # 目标位置（米）
        self.pos_step = 0.2        # 位置步长
        self.max_pos = 5.0         # 正方向极限
        self.min_pos = -5.0        # 负方向极限
        
        # 关节状态
        self.joint_position = 0.0
        self.joint_velocity = 0.0
        self.joint_effort = 0.0
        self.joint_timestamp = 0.0
        
        # 控制状态
        self.moving = False
        self.start_time = 0.0
        self.move_timeout = 5.0  # 运动超时时间
        
        # 统计数据
        self.position_updates = 0
        self.last_print_time = time.time()
        
        # 保存终端设置
        self.old_attr = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin.fileno())
        
        # 初始化显示
        self.init_display()
        
        self.get_logger().info("简单位置控制程序已启动")
        self.get_logger().info("按'h'键查看帮助")
    
    def init_display(self):
        """初始化显示"""
        print("\n" + "="*60)
        print("单轴位置控制程序 - 简化版")
        print("="*60)
        print()
        
        # 初始显示
        print("当前位置: 等待数据...")
        print("目标位置: 0.0000 m")
        print("位置误差: 等待数据...")
        print("运动状态: 未知")
        print("数据更新次数: 0")
        print()
        print("-"*60)
        print("操作: [w]上升 [s]下降 [x]回零 [+]增加步长 [-]减小步长")
        print("     [h]帮助 [q]退出")
        print("="*60)
        
        self.display_lines = 12  # 显示的总行数
    
    def joint_state_callback(self, msg):
        """关节状态回调"""
        try:
            idx = msg.name.index('joint_1')
            self.joint_position = msg.position[idx]
            if idx < len(msg.velocity):
                self.joint_velocity = msg.velocity[idx]
            if idx < len(msg.effort):
                self.joint_effort = msg.effort[idx]
            
            self.joint_timestamp = time.time()
            self.position_updates += 1
            
            # 检查是否到达目标
            position_error = abs(self.target_pos - self.joint_position)
            if self.moving and position_error < 0.005:  # 5mm误差
                self.moving = False
                self.get_logger().info(f"到达目标位置! 最终误差: {position_error:.4f} m")
            
            # 检查运动超时
            if self.moving and (time.time() - self.start_time) > self.move_timeout:
                self.moving = False
                self.get_logger().warn(f"运动超时! 当前误差: {position_error:.4f} m")
            
            # 更新显示（每秒4次）
            if self.position_updates % 25 == 0:
                self.update_display()
                
        except ValueError:
            if self.position_updates == 0:
                self.get_logger().warn("等待 joint_1 关节数据...")
        except Exception as e:
            self.get_logger().error(f"处理关节状态时出错: {e}")
    
    def update_display(self):
        """更新显示"""
        current_time = time.time()
        
        # 限制显示更新频率
        if hasattr(self, 'last_update_time'):
            if current_time - self.last_update_time < 0.1:  # 每秒最多10次
                return
        self.last_update_time = current_time
        
        # 计算位置误差
        position_error = abs(self.target_pos - self.joint_position)
        
        # 更新显示
        print("\033[3;0H", end="")  # 移动到第3行
        print("\033[K", end="")  # 清除行
        print(f"当前位置: {self.joint_position:8.4f} m", end="")
        
        print("\033[4;0H", end="")
        print("\033[K", end="")
        print(f"目标位置: {self.target_pos:8.4f} m", end="")
        
        print("\033[5;0H", end="")
        print("\033[K", end="")
        error_mm = position_error * 1000
        print(f"位置误差: {position_error:8.4f} m ({error_mm:8.1f} mm)", end="")
        
        print("\033[6;0H", end="")
        print("\033[K", end="")
        if self.moving:
            elapsed = current_time - self.start_time
            remaining = max(0, self.move_timeout - elapsed)
            print(f"运动状态: \033[36m运动中 ({elapsed:.1f}s)\033[0m", end="")
        else:
            print(f"运动状态: \033[32m就绪\033[0m", end="")
        
        print("\033[7;0H", end="")
        print("\033[K", end="")
        print(f"数据更新次数: {self.position_updates}", end="")
        
        print("\033[13;0H", end="")  # 移动到输入行
        print("\033[K", end="")
        print("输入命令: ", end="")
        sys.stdout.flush()
    
    def publish_position(self):
        """发布位置指令"""
        try:
            # 应用位置限制
            if self.target_pos > self.max_pos:
                self.target_pos = self.max_pos
                self.get_logger().warn(f"已到达正方向极限: {self.max_pos}")
            elif self.target_pos < self.min_pos:
                self.target_pos = self.min_pos
                self.get_logger().warn(f"已到达负方向极限: {self.min_pos}")
            
            # 创建并发布消息
            msg = Float64MultiArray()
            msg.data = [self.target_pos]
            self.pub_pos.publish(msg)
            
            # 设置运动状态
            self.moving = True
            self.start_time = time.time()
            
            self.get_logger().info(f"发布位置指令: {self.target_pos:.3f} m")
            
        except Exception as e:
            self.get_logger().error(f"发布位置指令失败: {e}")
    
    def get_key(self):
        """非阻塞获取键盘输入"""
        try:
            if select.select([sys.stdin], [], [], 0.01)[0]:
                return sys.stdin.read(1)
            return None
        except Exception:
            return None
    
    def show_help(self):
        """显示帮助信息"""
        print("\033[15;0H", end="")
        print("\033[K", end="")
        print("="*60)
        print("帮助信息:")
        print("  w - 向上运动 (目标位置减少)")
        print("  s - 向下运动 (目标位置增加)")
        print("  x - 回零 (目标位置设为0)")
        print("  + - 增加步长 (当前步长: {:.3f}m)".format(self.pos_step))
        print("  - - 减小步长")
        print("  0-9 - 预设位置 (0=0m, 1=0.1m, 2=0.2m, ...)")
        print("  h - 显示此帮助")
        print("  q - 退出程序")
        print("="*60)
        print("\033[13;0H", end="")
        print("\033[K", end="")
        print("输入命令: ", end="")
        sys.stdout.flush()
    
    def run(self):
        """主循环"""
        try:
            # 初始显示更新
            self.update_display()
            
            while rclpy.ok():
                # 处理ROS消息
                rclpy.spin_once(self, timeout_sec=0.01)
                
                # 检查键盘输入
                key = self.get_key()
                if not key:
                    continue
                
                pos_changed = False
                
                if key == 'w':  # 向上运动
                    new_pos = self.target_pos - self.pos_step
                    if new_pos >= self.min_pos:
                        self.target_pos = new_pos
                        pos_changed = True
                        self.get_logger().info(f"向上运动 {self.pos_step}m -> 目标位置: {self.target_pos:.3f}m")
                    else:
                        self.get_logger().warn(f"已达负方向极限 {self.min_pos}")
                        
                elif key == 's':  # 向下运动
                    new_pos = self.target_pos + self.pos_step
                    if new_pos <= self.max_pos:
                        self.target_pos = new_pos
                        pos_changed = True
                        self.get_logger().info(f"向下运动 {self.pos_step}m -> 目标位置: {self.target_pos:.3f}m")
                    else:
                        self.get_logger().warn(f"已达正方向极限 {self.max_pos}")
                        
                elif key == 'x':  # 回零
                    self.target_pos = 0.0
                    pos_changed = True
                    self.get_logger().info("执行回零操作")
                    
                elif key == '+':  # 增加步长
                    self.pos_step = min(self.pos_step * 1.5, 1.0)
                    self.get_logger().info(f"步长增加为: {self.pos_step:.3f} m")
                    self.update_display()
                    
                elif key == '-':  # 减小步长
                    self.pos_step = max(self.pos_step / 1.5, 0.01)
                    self.get_logger().info(f"步长减小为: {self.pos_step:.3f} m")
                    self.update_display()
                    
                elif key == 'h':  # 帮助
                    self.show_help()
                    
                elif key == 'q':  # 退出
                    self.get_logger().info("退出程序...")
                    break
                    
                elif key.isdigit():  # 数字键选择预设位置
                    try:
                        preset_num = int(key)
                        preset_positions = [
                            0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 
                            -0.1, -0.2, -0.3, -0.4
                        ]
                        if preset_num < len(preset_positions):
                            self.target_pos = preset_positions[preset_num]
                            pos_changed = True
                            self.get_logger().info(f"选择预设位置 {preset_num}: {self.target_pos:.3f} m")
                    except ValueError:
                        pass
                
                # 位置变化时发布新位置
                if pos_changed:
                    self.publish_position()
                    self.update_display()
                
                time.sleep(0.01)
                
        except KeyboardInterrupt:
            self.get_logger().info("收到键盘中断信号")
        except Exception as e:
            self.get_logger().error(f"程序运行错误: {e}")
        finally:
            self.cleanup()
    
    def cleanup(self):
        """清理资源"""
        try:
            # 恢复终端设置
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_attr)
            
            # 清屏
            print("\033[0;0H\033[J")
            
            self.get_logger().info("程序已退出")
            
        except Exception as e:
            print(f"清理过程中出现错误: {e}")

def main():
    """主函数"""
    rclpy.init(args=None)
    node = SimplePositionControl()
    
    try:
        node.run()
    finally:
        # 销毁节点
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()