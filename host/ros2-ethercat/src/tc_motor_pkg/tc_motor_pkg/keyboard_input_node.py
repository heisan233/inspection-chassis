#!/usr/bin/env python3
"""
键盘输入节点 - 顺序控制版
必须按照: 站号 -> 相机完成信号 -> 下一个站号 的顺序操作
"""
import rclpy
from rclpy.node import Node
from std_msgs.msg import Int32, String, Bool
import sys
import select
import tty
import termios
import time
from enum import Enum

class InputState(Enum):
    """输入状态枚举"""
    WAITING_FOR_STATION = 0    # 等待站号输入
    WAITING_FOR_CAMERA = 1     # 等待相机完成信号
    EMERGENCY_STOP = 2         # 紧急停止状态
    IDLE = 3                   # 空闲状态（刚启动时）

class SequentialKeyboardInputNode(Node):
    def __init__(self):
        super().__init__('sequential_keyboard_input_node')
        
        # 创建发布者
        self.pub_station = self.create_publisher(Int32, '/station_control/station_command', 10)
        self.pub_camera = self.create_publisher(Bool, '/camera/done', 10)
        self.pub_keyboard = self.create_publisher(String, '/station_control/keyboard_input', 10)
        
        # 输入状态
        self.input_state = InputState.IDLE
        self.last_station = None
        self.station_sent = False
        self.camera_sent = False
        
        # 保存终端设置
        self.old_attr = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin.fileno())
        
        # 状态标志
        self.running = True
        
        # 启动时显示3秒后进入等待站号状态
        self.start_time = time.time()
        
        # 初始化显示
        self.init_display()
        
        self.get_logger().info("顺序控制键盘输入节点已启动")
    
    def init_display(self):
        """初始化显示"""
        print("\033[2J\033[H")  # 清屏
        print("="*70)
        print("站点控制 - 顺序控制键盘输入界面")
        print("="*70)
        print("操作流程:")
        print("  1. 输入站号 (0-9) -> 运动到对应站点")
        print("  2. 输入 'c' -> 模拟相机拍照完成信号")
        print("  3. 系统自动返回初始位置，然后可以输入下一个站号")
        print("")
        print("控制命令:")
        print("  r : 立即返回初始位置（中断当前流程）")
        print("  e : 紧急停止")
        print("  s : 显示状态")
        print("  q : 退出程序")
        print("")
        print("站点位置配置:")
        print("  站点0: -0.6m (初始位)")
        print("  站点1: -1.0m")
        print("  站点2: -0.8m")
        print("  站点3: -0.7m")
        print("  站点4: -0.5m")
        print("  站点5: -0.4m")
        print("  站点6: -0.3m")
        print("  站点7: -0.1m")
        print("  站点8: 0.0m")
        print("  站点9: 0.1m")
        print("="*70)
        print("系统启动中，请稍候...")
    
    def update_display(self, message):
        """更新显示"""
        print("\033[24;0H\033[K", end="")  # 移动到第24行并清除
        print(f"系统状态: {self.get_state_text()}")
        print("\033[25;0H\033[K", end="")  # 移动到第25行并清除
        print(f"最新消息: {message}")
        print("\033[28;0H\033[K", end="")  # 移动到第28行（输入行）
        print("输入命令: ", end="")
        sys.stdout.flush()
    
    def get_state_text(self):
        """获取状态文本描述"""
        if self.input_state == InputState.IDLE:
            return "\033[33m启动中...\033[0m"
        elif self.input_state == InputState.WAITING_FOR_STATION:
            return "\033[32m等待输入站号 (0-9)\033[0m"
        elif self.input_state == InputState.WAITING_FOR_CAMERA:
            if self.last_station is not None:
                return f"\033[36m已发送站号{self.last_station}，等待输入'c'确认相机完成\033[0m"
            else:
                return "\033[36m等待输入'c'确认相机完成\033[0m"
        elif self.input_state == InputState.EMERGENCY_STOP:
            return "\033[31m紧急停止状态\033[0m"
        return "未知状态"
    
    def get_key(self):
        """获取键盘输入"""
        try:
            if select.select([sys.stdin], [], [], 0.01)[0]:
                return sys.stdin.read(1)
            return None
        except Exception:
            return None
    
    def send_station_command(self, station):
        """发送站号命令"""
        msg = Int32()
        msg.data = station
        self.pub_station.publish(msg)
        self.last_station = station
        self.station_sent = True
        self.input_state = InputState.WAITING_FOR_CAMERA
        self.update_display(f"已发送站号命令: {station}，请等待相机拍照完成后输入'c'")
    
    def send_camera_done(self):
        """发送相机完成信号"""
        msg = Bool()
        msg.data = True
        self.pub_camera.publish(msg)
        self.camera_sent = True
        self.input_state = InputState.WAITING_FOR_STATION
        self.station_sent = False
        self.update_display("已发送相机拍照完成信号，系统将返回初始位置，可以输入下一个站号")
    
    def reset_to_idle(self):
        """重置到空闲状态"""
        self.input_state = InputState.WAITING_FOR_STATION
        self.station_sent = False
        self.camera_sent = False
        self.update_display("已重置，等待输入站号")
    
    def emergency_stop(self):
        """紧急停止"""
        msg = String()
        msg.data = 'e'
        self.pub_keyboard.publish(msg)
        self.input_state = InputState.EMERGENCY_STOP
        self.update_display("已发送紧急停止命令")
    
    def return_to_home(self):
        """返回初始位置"""
        msg = Int32()
        msg.data = 0
        self.pub_station.publish(msg)
        self.input_state = InputState.WAITING_FOR_STATION
        self.station_sent = False
        self.update_display("已发送返回初始位置命令")
    
    def show_status(self):
        """显示状态"""
        msg = String()
        msg.data = 's'
        self.pub_keyboard.publish(msg)
        self.update_display("已发送状态查询命令")
    
    def run(self):
        """主循环"""
        try:
            while rclpy.ok() and self.running:
                rclpy.spin_once(self, timeout_sec=0.01)
                
                # 启动后3秒进入等待站号状态
                if self.input_state == InputState.IDLE and time.time() - self.start_time > 3:
                    self.input_state = InputState.WAITING_FOR_STATION
                    self.update_display("系统已就绪，可以输入站号")
                
                key = self.get_key()
                if not key:
                    continue
                
                # 处理退出命令（任何状态下都可以退出）
                if key == 'q':
                    self.get_logger().info("退出程序...")
                    self.running = False
                    break
                
                # 紧急停止命令（任何状态下都可以执行）
                elif key.lower() == 'e':
                    self.emergency_stop()
                    continue
                
                # 返回初始位置命令（任何状态下都可以执行）
                elif key.lower() == 'r':
                    self.return_to_home()
                    continue
                
                # 状态查询命令（任何状态下都可以执行）
                elif key.lower() == 's':
                    self.show_status()
                    continue
                
                # 根据当前状态处理其他输入
                if self.input_state == InputState.WAITING_FOR_STATION:
                    if key.isdigit():  # 站号命令
                        station = int(key)
                        if 0 <= station <= 9:
                            self.send_station_command(station)
                        else:
                            self.update_display(f"无效站号: {station} (有效: 0-9)")
                    else:
                        self.update_display(f"当前状态需要输入站号 (0-9)，而不是: {key}")
                
                elif self.input_state == InputState.WAITING_FOR_CAMERA:
                    if key.lower() == 'c':  # 相机完成
                        self.send_camera_done()
                    elif key.isdigit():  # 尝试输入站号，给出提示
                        self.update_display(f"请先输入'c'确认相机完成，当前不能输入站号: {key}")
                    else:
                        self.update_display(f"当前状态需要输入'c'确认相机完成，而不是: {key}")
                
                elif self.input_state == InputState.EMERGENCY_STOP:
                    if key.lower() == 'r':  # 从紧急停止恢复
                        self.reset_to_idle()
                    else:
                        self.update_display(f"紧急停止状态，请输入'r'恢复或'q'退出，而不是: {key}")
                
                else:  # IDLE状态
                    self.update_display(f"系统启动中，请稍候...")
                
                time.sleep(0.05)
                
        except KeyboardInterrupt:
            self.get_logger().info("收到键盘中断信号")
        except Exception as e:
            self.get_logger().error(f"程序运行错误: {e}")
        finally:
            self.cleanup()
    
    def cleanup(self):
        """清理资源"""
        try:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_attr)
            print("\033[0;0H\033[J")  # 清屏
            self.get_logger().info("程序已退出")
        except Exception as e:
            print(f"清理过程中出现错误: {e}")
    
    def destroy_node(self):
        """重写销毁节点方法"""
        try:
            self.get_logger().info("键盘输入节点正在关闭...")
            super().destroy_node()
        except Exception as e:
            self.get_logger().warning(f"销毁节点时出现警告: {e}")

def main():
    """主函数"""
    rclpy.init(args=None)
    node = SequentialKeyboardInputNode()
    
    try:
        node.run()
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