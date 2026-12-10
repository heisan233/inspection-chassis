#!/usr/bin/env python3
"""
单轴（升降轴joint_1）速度控制键盘程序
适配ROS2 velocity_controller（仅发布1维速度命令）
无需管理员权限，基于原生Python库（无第三方依赖）
"""
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float64MultiArray
import sys
import select
import tty
import termios

class SingleAxisKeyboardControl(Node):
    def __init__(self):
        super().__init__('single_axis_velocity_control')
        # 创建发布者：指向升降轴的速度控制器话题（仅发布1维数据）
        self.pub = self.create_publisher(Float64MultiArray, '/velocity_controller/commands', 10)
        
        # 单轴配置（仅控制升降轴）
        self.velocity = 0.0  # 当前轴速度（初始停止）
        self.step = 0.2      # 每次按键的速度步长（根据硬件调整，单位：rad/s或m/s）
        
        # 保存终端原始属性，确保退出后恢复
        self.old_attr = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin.fileno())  # 设置终端为无缓冲模式
        self.print_instructions()  # 打印操作说明
    
    def print_instructions(self):
        """打印单轴操作指令"""
        print("\n========== 升降轴速度控制指令 ==========")
        print("  [w]: 上升（速度+{}）    [s]: 下降（速度-{}）".format(self.step, self.step))
        print("  [a]: 减速（速度-{}）     [d]: 加速（速度+{}）".format(self.step, self.step))
        print("  [x]: 立即停止           [q]: 退出程序")
        print("========================================")
        print(f"当前升降轴速度: {self.velocity:.2f} (单位：rad/s或m/s)")
    
    def get_key(self):
        """非阻塞获取键盘输入（无第三方库依赖）"""
        try:
            if select.select([sys.stdin], [], [], 0.1)[0]:
                return sys.stdin.read(1)
            return None
        except Exception as e:
            self.get_logger().warn(f"获取按键异常: {e}")
            return None
    
    def run(self):
        """主循环：监听按键并发布速度指令"""
        try:
            while rclpy.ok():
                key = self.get_key()
                updated = False  # 标记速度是否更新
                
                if key:
                    if key == 'w':  # 上升（正速度增加）
                        self.velocity += self.step
                        updated = True
                    elif key == 's':  # 下降（负速度增加）
                        self.velocity -= self.step
                        updated = True
                    elif key == 'a':  # 减速（向0靠近）
                        if abs(self.velocity) < self.step:
                            self.velocity = 0.0
                        else:
                            self.velocity -= self.step if self.velocity > 0 else -self.step
                        updated = True
                    elif key == 'd':  # 加速（远离0）
                        self.velocity += self.step if self.velocity > 0 else -self.step
                        updated = True
                    elif key == 'x':  # 立即停止
                        self.velocity = 0.0
                        updated = True
                    elif key == 'q':  # 退出程序
                        self.get_logger().info("收到退出指令，停止升降轴并退出...")
                        self.velocity = 0.0  # 退出前停止
                        updated = True
                        break  # 退出循环
                    
                    # 速度更新后发布指令（仅1维数据，匹配单轴控制器）
                    if updated:
                        msg = Float64MultiArray()
                        msg.data = [self.velocity]  # 单轴仅需1个数值（对应joint_1）
                        self.pub.publish(msg)
                        # 实时打印当前速度（覆盖行显示，更整洁）
                        print(f"当前升降轴速度: {self.velocity:.2f} (单位：rad/s或m/s)  ", end='\r')
            
            # 退出时发布停止指令
            stop_msg = Float64MultiArray(data=[0.0])
            self.pub.publish(stop_msg)
            self.get_logger().info("已发布停止指令，程序退出")
        
        finally:
            # 恢复终端原始属性（关键：避免程序退出后终端输入异常）
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_attr)
    
    def destroy_node(self):
        """销毁节点时确保终端属性恢复"""
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_attr)
        super().destroy_node()

def main():
    """程序入口"""
    rclpy.init()  # 初始化ROS2
    node = SingleAxisKeyboardControl()
    try:
        node.run()  # 运行主循环
    except KeyboardInterrupt:
        # 捕获Ctrl+C，优雅退出
        node.get_logger().info("捕获Ctrl+C，程序退出")
    finally:
        node.destroy_node()  # 销毁节点
        rclpy.shutdown()     # 关闭ROS2

if __name__ == '__main__':
    main()