#!/usr/bin/env python3
"""
单轴位置控制 - 确保正确关闭版本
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
import signal
import threading

class RobustPositionControl(Node):
    def __init__(self):
        super().__init__('robust_position_control')
        
        # 设置信号处理
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)
        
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
        self.target_pos = 0.0
        self.pos_step = 0.2
        self.max_pos = 0.2
        self.min_pos = -1.1
        
        # 状态标志
        self.shutting_down = False
        self.cleanup_done = False
        self.force_exit = False
        
        # 关节状态
        self.joint_position = 0.0
        self.joint_velocity = 0.0
        
        # 保存终端设置
        self.old_attr = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin.fileno())
        
        # 创建清理线程锁
        self.cleanup_lock = threading.Lock()
        
        # 显示初始化
        self.init_display()
        
        self.get_logger().info("鲁棒位置控制程序已启动")
    
    def signal_handler(self, sig, frame):
        """信号处理函数"""
        if self.shutting_down:
            self.get_logger().warn("收到重复终止信号，强制退出")
            self.force_exit = True
            return
        
        self.get_logger().info(f"收到信号 {sig}，开始清理...")
        self.shutting_down = True
        
        # 在新线程中执行清理，避免阻塞信号处理
        cleanup_thread = threading.Thread(target=self.async_cleanup)
        cleanup_thread.daemon = True
        cleanup_thread.start()
        
        # 等待一小段时间让清理开始
        time.sleep(0.5)
    
    def async_cleanup(self):
        """异步清理"""
        with self.cleanup_lock:
            if self.cleanup_done:
                return
            
            try:
                self.get_logger().info("执行清理...")
                
                # 1. 停止所有运动
                if hasattr(self, 'joint_position'):
                    self.get_logger().info("发送停止指令...")
                    msg = Float64MultiArray()
                    msg.data = [self.joint_position]  # 当前位置
                    for _ in range(3):
                        self.pub_pos.publish(msg)
                        time.sleep(0.1)
                
                # 2. 等待一小段时间
                time.sleep(0.5)
                
                # 3. 销毁发布者和订阅者
                self.get_logger().info("销毁ROS资源...")
                self.destroy_subscription(self.joint_state_sub)
                self.destroy_publisher(self.pub_pos)
                
                # 4. 恢复终端
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_attr)
                
                self.cleanup_done = True
                self.get_logger().info("清理完成")
                
            except Exception as e:
                self.get_logger().error(f"清理过程中出错: {e}")
    
    def init_display(self):
        """初始化显示"""
        print("\033[2J\033[H")  # 清屏
        print("="*60)
        print("鲁棒位置控制程序")
        print("="*60)
        print(f"目标位置: {self.target_pos:.4f} m")
        print(f"当前位置: 等待数据...")
        print(f"当前速度: 等待数据...")
        print(f"位置步长: {self.pos_step:.4f} m")
        print("-"*60)
        print("操作: [w]上升 [s]下降 [x]回零 [q]退出")
        print("="*60)
    
    def update_display(self):
        """更新显示"""
        print("\033[4;0H\033[K", end="")
        print(f"当前位置: {self.joint_position:.4f} m", end="")
        print("\033[5;0H\033[K", end="")
        print(f"当前速度: {self.joint_velocity:.4f} m/s", end="")
        sys.stdout.flush()
    
    def joint_state_callback(self, msg):
        """关节状态回调"""
        try:
            idx = msg.name.index('joint_1')
            self.joint_position = msg.position[idx]
            if idx < len(msg.velocity):
                self.joint_velocity = msg.velocity[idx]
            self.update_display()
        except ValueError:
            pass
    
    def publish_position(self, position):
        """发布位置指令"""
        try:
            # 限制位置
            position = max(self.min_pos, min(self.max_pos, position))
            
            msg = Float64MultiArray()
            msg.data = [position]
            self.pub_pos.publish(msg)
            self.get_logger().info(f"发布位置: {position:.3f} m")
        except Exception as e:
            self.get_logger().error(f"发布位置失败: {e}")
    
    def get_key(self):
        """获取键盘输入"""
        try:
            if select.select([sys.stdin], [], [], 0.01)[0]:
                return sys.stdin.read(1)
            return None
        except Exception:
            return None
    
    def run(self):
        """主循环"""
        try:
            while rclpy.ok() and not self.shutting_down:
                rclpy.spin_once(self, timeout_sec=0.01)
                
                key = self.get_key()
                if key:
                    if key == 'w':
                        self.target_pos -= self.pos_step
                        self.publish_position(self.target_pos)
                    elif key == 's':
                        self.target_pos += self.pos_step
                        self.publish_position(self.target_pos)
                    elif key == 'x':
                        self.target_pos = 0.0
                        self.publish_position(self.target_pos)
                    elif key == 'q':
                        self.shutting_down = True
                        break
                
                time.sleep(0.05)
            
            # 等待清理完成
            timeout = 5.0  # 5秒超时
            start_time = time.time()
            
            while not self.cleanup_done and time.time() - start_time < timeout:
                if self.force_exit:
                    break
                time.sleep(0.1)
            
        except Exception as e:
            self.get_logger().error(f"程序运行错误: {e}")
        finally:
            # 确保清理完成
            if not self.cleanup_done:
                self.async_cleanup()
            
            # 清屏
            print("\033[0;0H\033[J")

def main():
    rclpy.init(args=None)
    node = RobustPositionControl()
    
    try:
        node.run()
    finally:
        # 尝试正常销毁节点
        try:
            node.destroy_node()
        except:
            pass
        
        # 尝试关闭rclpy
        try:
            rclpy.shutdown()
        except:
            pass

if __name__ == '__main__':
    main()