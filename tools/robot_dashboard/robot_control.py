#!/usr/bin/env python3

import os
import math
from pathlib import Path
import yaml
from contextlib import asynccontextmanager
from fastapi import Request
from fastapi.responses import JSONResponse
from rclpy.signals import SignalHandlerOptions
import time
import threading
import serial
import rclpy
import struct
from rclpy.node import Node
from geometry_msgs.msg import Twist
from std_msgs.msg import Float64MultiArray
from sensor_msgs.msg import JointState

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import uvicorn

hardware = yaml.safe_load(Path("/hardware.yaml").read_text())
SERIAL_PORT = "/dev/ptz"
BAUDRATE = hardware["ptz"]["baudrate"]
MOTION_ENABLED = os.environ.get("ENABLE_MOTION") == "true"

# 串口锁（防止多个线程同时访问）
serial_lock = threading.Lock()

# 定义请求模型
class LEDControlRequest(BaseModel):
    status_flag: int

class SpeedLimitRequest(BaseModel):
    linear: float
    angular: float

# LED 状态映射
STATUS_MAP = {
    1: 0x07D1,
    2: 0x07D2,
    3: 0x07D3,
    4: 0x07D4,
    5: 0x07D5,
    6: 0x07D6,
    7: 0x07D7,
    8: 0x07D8,
    9: 0x07D9,
    10: 0x07DA,
    11: 0x07DB,
    12: 0x07DC,
    13: 0x07DD,
    14: 0x07DE,
    15: 0x07DF,
    16: 0x07E0,
}

SLAVE_ID = 1

# Modbus CRC16
def crc16(data: bytes):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc.to_bytes(2, "little")

class BMSPort:
    def __init__(self, serial_port, pack_id=1):
        self.addr = pack_id
        self.ser = serial_port

    def set_pack(self, pack_id):
        self.addr = pack_id

    def ascii_hex(self, value):
        return f"{value:02X}".encode()

    def calc_lchksum(self, lenid):
        d1 = (lenid >> 8) & 0xF
        d2 = (lenid >> 4) & 0xF
        d3 = lenid & 0xF
        s = (d1 + d2 + d3) & 0xF
        return ((~s + 1) & 0xF)

    def calc_chksum(self, body):
        total = sum(body) & 0xFFFF
        return ((~total + 1) & 0xFFFF)

    def build_frame(self, cid2):
        SOI = b'\x7E'
        EOI = b'\x0D'
        VER = b'25'
        ADR = self.ascii_hex(self.addr)
        CID1 = b'46'
        CID2 = self.ascii_hex(cid2)
        INFO = self.ascii_hex(self.addr)
        lenid = len(INFO)
        lchk = self.calc_lchksum(lenid)
        length = f"{lchk:X}{lenid:03X}".encode()
        body = VER + ADR + CID1 + CID2 + length + INFO
        chk = self.calc_chksum(body)
        chksum = f"{chk:04X}".encode()
        return SOI + body + chksum + EOI

    def read_frame(self):
        if not self.ser or not self.ser.is_open:
            return None
        raw = self.ser.read_until(b'\x0D')
        if not raw or raw[0] != 0x7E:
            return None
        return raw

    def parse_common(self, raw):
        data = raw[1:-1]
        hex_bytes = bytes.fromhex(data.decode())
        rtn = hex_bytes[3]
        if rtn != 0x00:
            raise RuntimeError("BMS返回错误")
        return hex_bytes[6:-2]

    def parse_analog(self, info):
        idx = 1
        idx += 1
        M = info[idx]
        idx += 1 + 2 * M
        N = info[idx]
        idx += 1
        temps = []
        for _ in range(N):
            t = (info[idx] << 8) | info[idx + 1]
            temps.append((t - 2730) / 10)
            idx += 2
        current_raw = struct.unpack(">h", info[idx:idx + 2])[0]
        # 调试输出原始电流值
        print(f"BMS原始电流值: {current_raw}")
        # 正常显示电流值，包括正负
        current = current_raw * 0.01
        idx += 2
        voltage = ((info[idx] << 8) | info[idx + 1]) / 1000.0
        idx += 2
        remain = ((info[idx] << 8) | info[idx + 1]) * 0.01
        idx += 2
        idx += 1
        full_cap = ((info[idx] << 8) | info[idx + 1]) * 0.01
        soc = int((remain / full_cap) * 100) if full_cap > 0 else 0
        return voltage, current, remain, soc, temps

    def parse_alarm(self, info):
        idx = 1
        idx += 1
        M = info[idx]
        idx += 1 + M
        N = info[idx]
        idx += 1 + N
        idx += 3
        protect1 = info[idx]
        protect2 = info[idx + 1]
        return (protect1 != 0 or protect2 != 0)

    def read_status(self):
        with serial_lock:
            if not self.ser or not self.ser.is_open:
                return None
            try:
                # 读取模拟量
                self.ser.write(self.build_frame(0x42))
                analog_raw = self.read_frame()
                if not analog_raw:
                    raise RuntimeError("无响应")
                analog_info = self.parse_common(analog_raw)
                voltage, current, remain, soc, temps = self.parse_analog(analog_info)
                # 读取告警
                self.ser.write(self.build_frame(0x44))
                alarm_raw = self.read_frame()
                if not alarm_raw:
                    raise RuntimeError("无响应")
                alarm_info = self.parse_common(alarm_raw)
                alarm = self.parse_alarm(alarm_info)
                return {
                    "voltage": voltage,
                    "current": current,
                    "soc": soc,
                    "temperature": temps[0] if temps else 0,
                    "alarm": alarm
                }
            except Exception as e:
                raise e

# 机器人控制器类
class RobotController:
    def joint_state_cb(self, msg):
        """关节状态回调"""
        if self.JOINT_NAME in msg.name:
            idx = msg.name.index(self.JOINT_NAME)
            if idx >= len(msg.position) or not math.isfinite(msg.position[idx]):
                return
            self.current_pos = msg.position[idx]
            self.last_feedback = time.monotonic()
            if self.target_pos is None:
                self.target_pos = self.current_pos

    def control_loop(self):
        """升降机控制循环"""
        if self.jog_direction == 0:
            return

        if self.current_pos is None or time.monotonic() - self.last_feedback > 1.0:
            self.jog_direction = 0
            return

        self.target_pos -= self.jog_direction * self.STEP

        if self.target_pos < self.MAX_POS:
            self.target_pos = self.MAX_POS
            self.jog_direction = 0

        if self.target_pos > self.MIN_POS:
            self.target_pos = self.MIN_POS
            self.jog_direction = 0

        msg = Float64MultiArray()
        msg.data = [self.target_pos]
        self.lift_publisher.publish(msg)

    def __init__(self):
        # ROS2节点初始化
        rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
        self.node = Node('robot_controller')

        # =============================
        # Lift 参数
        # =============================
        self.JOINT_NAME = hardware["lift"]["joint"]
        self.current_pos = None
        self.last_feedback = 0.0
        self.target_pos = None
        self.MAX_POS = hardware["lift"]["top"]
        self.MIN_POS = hardware["lift"]["home"]
        self.STEP = 0.005
        self.jog_direction = 0

        # 创建升降机控制发布者
        self.lift_publisher = self.node.create_publisher(
            Float64MultiArray,
            "/position_controller/commands",
            10
        )

        # 订阅关节状态
        self.node.create_subscription(
            JointState,
            "/joint_states",
            self.joint_state_cb,
            10
        )

        # 控制循环
        self.control_loop_timer = self.node.create_timer(
            0.05,
            self.control_loop
        )

        # =============================
        # 底盘控制
        # =============================
        self.cmd_vel_publisher = self.node.create_publisher(Twist, '/cmd_vel', 10)
        self.max_linear = 0.5
        self.max_angular = 1.0

        # 连续移动参数
        self.continuous_move_active = False
        self.current_linear = 0.0
        self.current_angular = 0.0
        self.continuous_move_timer = None

        # 初始化串口（用于LED和BMS）
        self.serial_port = serial.Serial(
            SERIAL_PORT, BAUDRATE, timeout=0.5, write_timeout=1, exclusive=True
        )

        # BMS状态
        self.battery_status = {
            "voltage": 0.0,
            "current": 0.0,
            "soc": 0.0,
            "temperature": 0.0,
            "alarm": False
        }

        # BMS状态缓存
        global battery_cache
        battery_cache = {
            1: {},
            2: {}
        }

        # 启动ROS2节点线程
        self.ros_thread = threading.Thread(target=self._spin_ros_node)
        self.ros_thread.daemon = True
        self.ros_thread.start()

    def _spin_ros_node(self):
        rclpy.spin(self.node)

    def set_speed_limit(self, linear, angular):
        """设置速度限制"""
        self.max_linear = max(0.0, min(2.0, linear))  # 线速度限制0-2.0
        self.max_angular = max(0.0, min(3.0, angular))  # 角速度限制0-3.0

    def move(self, x=0.0, th=0.0):
        """控制底盘移动（单次命令）"""
        # 使用归一化值（-1.0 到 1.0）
        msg = Twist()
        msg.linear.x = x * self.max_linear
        msg.angular.z = th * self.max_angular
        self.cmd_vel_publisher.publish(msg)

    def continuous_move(self, x=0.0, th=0.0):
        """启动连续移动"""
        # 设置新的移动参数
        self.current_linear = x
        self.current_angular = th
        self.continuous_move_active = True

        # 如果定时器不存在，创建新的定时器
        if not self.continuous_move_timer:
            self.continuous_move_timer = self.node.create_timer(0.1, self._continuous_move_callback)

        # 立即发送一次新的移动命令，确保动作快速响应
        self.move(self.current_linear, self.current_angular)

    def _continuous_move_callback(self):
        """连续移动定时器回调"""
        if not self.continuous_move_active:
            return

        # 持续发送速度命令
        self.move(self.current_linear, self.current_angular)

    def forward(self):
        """持续前进"""
        self.continuous_move(x=1.0, th=0.0)

    def backward(self):
        """持续后退"""
        self.continuous_move(x=-1.0, th=0.0)

    def left(self):
        """持续左转"""
        self.continuous_move(x=0.0, th=1.0)

    def right(self):
        """持续右转"""
        self.continuous_move(x=0.0, th=-1.0)

    def stop(self):
        """停止底盘"""
        # 停止连续移动
        self.continuous_move_active = False
        self.current_linear = 0.0
        self.current_angular = 0.0

        # 销毁定时器
        if self.continuous_move_timer:
            self.node.destroy_timer(self.continuous_move_timer)
            self.continuous_move_timer = None

        # 发送停止命令
        msg = Twist()
        self.cmd_vel_publisher.publish(msg)

    def jog_up(self):
        """升降机上升"""
        self.jog_direction = 1

    def jog_down(self):
        """升降机下降"""
        self.jog_direction = -1

    def jog_stop(self):
        """升降机停止"""
        self.jog_direction = 0

    def set_lift_position(self, position):
        """设置升降机目标位置"""
        if not math.isfinite(position):
            raise ValueError("无效的目标位置")
        # 停止当前的点动控制
        self.jog_direction = 0

        # 限制位置在有效范围内
        self.target_pos = max(self.MAX_POS, min(self.MIN_POS, position))

        # 立即发送目标位置命令
        msg = Float64MultiArray()
        msg.data = [self.target_pos]
        self.lift_publisher.publish(msg)

        return {"target_position": self.target_pos}

    def control_led(self, status_flag):
        """控制LED灯带"""
        self.node.get_logger().info(f"LED control requested: flag={status_flag}")
        if status_flag not in STATUS_MAP:
            return False

        value = STATUS_MAP[status_flag]
        register = 0x0897  # LED控制寄存器地址

        # 构造 Modbus RTU 帧
        frame = struct.pack(">B B H H",
                            SLAVE_ID,
                            6,
                            register,
                            value)
        frame += crc16(frame)
        with serial_lock:
            if self.serial_port and self.serial_port.is_open:
                self.serial_port.write(frame)
                time.sleep(0.05)
                resp = self.serial_port.read(8)
                return resp == frame
        return False

    def get_battery_status(self):
        """获取电池状态"""
        return self.battery_status

    def get_current_status(self):
        """获取当前状态"""
        return {
            "linear_speed": self.current_linear * self.max_linear,
            "angular_speed": self.current_angular * self.max_angular,
            "lift_position": self.current_pos,
            "lift_target_position": self.target_pos
        }

    def gimbal_self_check(self):
        """云台自检功能"""
        self.node.get_logger().info("开始云台自检")
        # 发送云台自检命令: ff 01 00 0f 00 00 10
        address = hardware["ptz"]["address"]
        command = bytes([255, address, 0, 15, 0, 0, (address + 15) % 256])
        with serial_lock:
            if self.serial_port and self.serial_port.is_open:
                self.serial_port.write(command)
                time.sleep(0.05)
                resp = self.serial_port.read(10)  # 读取响应
                self.node.get_logger().info(f"云台自检响应: {resp}")
                return bool(resp)
        self.node.get_logger().error("串口未打开，无法执行云台自检")
        return False

# BMS状态轮询线程
def poll_bms_status():
    """轮询BMS状态"""
    bms = BMSPort(robot_controller.serial_port)
    while True:
        try:
            # 读取PACK1状态
            try:
                bms.set_pack(1)
                pack1_status = bms.read_status()
                if pack1_status:
                    battery_cache[1] = pack1_status
                    robot_controller.battery_status = pack1_status
            except Exception as e:
                robot_controller.node.get_logger().error(f"BMS PACK1 error: {e}")

            time.sleep(1)

            # 读取PACK2状态
            try:
                bms.set_pack(2)
                pack2_status = bms.read_status()
                if pack2_status:
                    battery_cache[2] = pack2_status
            except Exception as e:
                robot_controller.node.get_logger().error(f"BMS PACK2 error: {e}")
        except Exception as e:
            robot_controller.node.get_logger().error(f"BMS poll error: {e}")

        time.sleep(1)

@asynccontextmanager
async def lifespan(app):
    global robot_controller
    robot_controller = RobotController()
    threading.Thread(target=poll_bms_status, daemon=True).start()
    try:
        yield
    finally:
        robot_controller.jog_direction = 0
        if robot_controller.continuous_move_active:
            robot_controller.stop()
        rclpy.shutdown()
        robot_controller.ros_thread.join(timeout=2)
        robot_controller.node.destroy_node()
        with serial_lock:
            robot_controller.serial_port.close()


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def require_manual_access(request: Request, call_next):
    if request.method == "POST":
        if not MOTION_ENABLED:
            return JSONResponse({"detail": "当前只允许查看状态"}, status_code=403)
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "仅允许本机同源网页操作"}, status_code=403)
    return await call_next(request)


# 定义API端点
@app.post("/base/forward", tags=["底盘控制"])
def move_forward():
    robot_controller.forward()
    return {"message": "持续向前移动"}

@app.post("/base/backward", tags=["底盘控制"])
def move_backward():
    robot_controller.backward()
    return {"message": "持续向后移动"}

@app.post("/base/left", tags=["底盘控制"])
def move_left():
    robot_controller.left()
    return {"message": "持续向左旋转"}

@app.post("/base/right", tags=["底盘控制"])
def move_right():
    robot_controller.right()
    return {"message": "持续向右旋转"}

@app.post("/base/stop", tags=["底盘控制"])
def stop_base():
    robot_controller.stop()
    return {"message": "停止移动"}

@app.post("/base/speed_limit", tags=["底盘控制"])
def set_speed_limit_endpoint(request: SpeedLimitRequest):
    if request.linear < 0 or request.linear > 2.0:
        raise HTTPException(status_code=400, detail="线速度限制必须在0-2.0之间")
    if request.angular < 0 or request.angular > 3.0:
        raise HTTPException(status_code=400, detail="角速度限制必须在0-3.0之间")

    robot_controller.set_speed_limit(request.linear, request.angular)
    return {"max_linear": request.linear, "max_angular": request.angular}

@app.get("/robot/status", tags=["状态查询"])
def get_robot_status():
    """获取机器人当前状态"""
    return robot_controller.get_current_status()

@app.post("/lift/up", tags=["升降机控制"])
def lift_up():
    robot_controller.jog_up()
    return {"message": "升降机上升"}

@app.post("/lift/down", tags=["升降机控制"])
def lift_down():
    robot_controller.jog_down()
    return {"message": "升降机下降"}

@app.post("/lift/stop", tags=["升降机控制"])
def lift_stop():
    robot_controller.jog_stop()
    return {"message": "升降机停止"}

@app.post("/lift/set_position", tags=["升降机控制"])
def set_lift_position(request: dict):
    """设置升降机目标位置"""
    position = request.get("position")
    try:
        position = float(position)
        result = robot_controller.set_lift_position(position)
        return result
    except (ValueError, TypeError):
        raise HTTPException(400, "无效的位置值")

@app.post("/led/control", tags=["LED控制"])
def led_control(request: LEDControlRequest):
    if request.status_flag < 1 or request.status_flag > 16:
        raise HTTPException(status_code=400, detail="状态标识必须在1-16之间")

    result = robot_controller.control_led(request.status_flag)
    if result:
        return {"message": "LED控制成功", "status_flag": request.status_flag}
    else:
        raise HTTPException(status_code=500, detail="LED控制失败")

@app.get("/battery/status", tags=["电池状态"])
def get_battery_status():
    return {
        "pack1": battery_cache[1] if 1 in battery_cache and battery_cache[1] else {
            "voltage": 0.0,
            "current": 0.0,
            "soc": 0,
            "temperature": 0.0,
            "alarm": False
        },
        "pack2": battery_cache[2] if 2 in battery_cache and battery_cache[2] else {
            "voltage": 0.0,
            "current": 0.0,
            "soc": 0,
            "temperature": 0.0,
            "alarm": False
        }
    }

@app.post("/gimbal/self_check", tags=["云台控制"])
def gimbal_self_check():
    """执行云台自检"""
    result = robot_controller.gimbal_self_check()
    if result:
        return {"message": "云台已应答自检请求"}
    else:
        raise HTTPException(status_code=500, detail="云台自检执行失败")

# 提供HTML仪表盘
@app.get("/robot/dashboard", response_class=HTMLResponse)
def get_dashboard():
    html_content = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>机器人控制仪表盘</title>
    <style>
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            margin: 0;
            padding: 20px;
            background-color: #f5f7fa;
            color: #333;
        }
        .container {
            max-width: 1200px;
            margin: 0 auto;
        }
        h1 {
            text-align: center;
            color: #2c3e50;
            margin-bottom: 30px;
            font-size: 2.5em;
            font-weight: 600;
        }
        .panel {
            background-color: white;
            border-radius: 12px;
            padding: 24px;
            margin: 20px 0;
            box-shadow: 0 4px 12px rgba(0,0,0,0.08);
            transition: box-shadow 0.3s ease;
        }
        .panel:hover {
            box-shadow: 0 6px 16px rgba(0,0,0,0.12);
        }
        .control-group {
            margin-bottom: 15px;
        }
        button {
            padding: 12px 24px;
            margin: 6px;
            font-size: 16px;
            font-weight: 500;
            background-color: #3498db;
            color: white;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            transition: all 0.2s ease;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }
        button:hover {
            background-color: #2980b9;
            transform: translateY(-1px);
            box-shadow: 0 4px 8px rgba(0,0,0,0.15);
        }
        button:active {
            transform: translateY(0);
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }
        button.stop {
            background-color: #e74c3c;
        }
        button.stop:hover {
            background-color: #c0392b;
        }
        input[type="number"] {
            padding: 10px 12px;
            font-size: 14px;
            width: 90px;
            border: 2px solid #e1e8ed;
            border-radius: 6px;
            transition: border-color 0.2s ease;
        }
        input[type="number"]:focus {
            outline: none;
            border-color: #3498db;
        }
        label {
            margin: 0 12px 0 6px;
            font-weight: 500;
        }
        .status {
            font-weight: 600;
            color: #2c3e50;
        }
        .battery {
            color: #3498db;
        }
        /* 电池进度条样式 */
        .battery-container {
            margin: 18px 0;
            padding: 15px;
            background-color: #f8f9fa;
            border-radius: 8px;
            border-left: 4px solid #3498db;
        }
        .battery-title {
            font-weight: 600;
            margin-bottom: 8px;
            color: #2c3e50;
            font-size: 16px;
        }
        .battery-bar {
            width: 100%;
            height: 24px;
            background-color: #e9ecef;
            border-radius: 8px;
            overflow: hidden;
            position: relative;
            box-shadow: inset 0 1px 3px rgba(0,0,0,0.1);
        }
        .battery-level {
            height: 100%;
            transition: width 0.3s ease, background-color 0.3s ease;
            border-radius: 8px;
        }
        .battery-text {
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            text-align: center;
            line-height: 24px;
            color: #2c3e50;
            font-size: 13px;
            font-weight: 600;
        }
        /* 不同电量的颜色 */
        .battery-level.high {
            background-color: #4CAF50;
        }
        .battery-level.medium {
            background-color: #FFC107;
        }
        .battery-level.low {
            background-color: #FF5722;
        }
        .battery-level.critical {
            background-color: #F44336;
        }
        /* 电池详情信息 */
        .battery-info {
            margin-top: 8px;
            font-size: 13px;
            color: #546e7a;
            display: flex;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 10px;
        }
        .battery-info span {
            flex: 1;
            min-width: 120px;
            padding: 4px 0;
        }
        .system-status {
            color: #f39c12;
        }
        /* 系统状态卡片样式 */
        .system-status-panel {
            border-left: 4px solid #f39c12;
        }
        h2 {
            color: #2c3e50;
            margin-top: 0;
            margin-bottom: 20px;
            font-size: 1.5em;
            font-weight: 600;
            padding-bottom: 8px;
            border-bottom: 2px solid #f0f0f0;
        }
        /* LED按钮样式 */
        .led-buttons {
            display: flex;
            flex-wrap: wrap;
            gap: 12px;
        }
        .led-button {
            padding: 10px 16px;
            font-size: 14px;
            font-weight: 500;
            background-color: #2ecc71;
            border-radius: 6px;
            transition: all 0.2s ease;
        }
        .led-button:hover {
            background-color: #27ae60;
            transform: translateY(-1px);
            box-shadow: 0 4px 8px rgba(0,0,0,0.15);
        }
        /* 控制区域布局 */
        .control-section {
            display: flex;
            gap: 24px;
            flex-wrap: wrap;
            justify-content: space-between;
        }
        .control-column {
            flex: 1;
            min-width: 300px;
        }
        /* 底盘控制菱形布局 */
        .base-controls {
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 12px;
            margin: 20px 0;
        }
        .base-controls-row {
            display: flex;
            gap: 12px;
        }
        /* LED控制网格布局 */
        .led-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
            gap: 12px;
            margin: 20px 0;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>机器人控制仪表盘</h1>

        <!-- 系统状态 -->
        <div class="panel system-status-panel">
            <h2>系统状态</h2>
            <div class="control-group">
                <p>连接状态: <span id="connectionStatus" class="status system-status">未连接</span></p>
                <p>ROS2状态: <span id="rosStatus" class="status system-status">未初始化</span></p>
            </div>
        </div>

        <!-- 电池状态 -->
        <div class="panel">
            <h2>电池状态</h2>

            <!-- 电池1状态 -->
            <div class="battery-container">
                <div class="battery-title">电池 PACK1</div>
                <div class="battery-bar">
                    <div id="battery1Level" class="battery-level"></div>
                    <div id="battery1Text" class="battery-text">0%</div>
                </div>
                <div class="battery-info">
                    <span>电压: <span id="battery1Voltage">-</span> V</span>
                    <span>电流: <span id="battery1Current">-</span> A</span>
                    <span>温度: <span id="battery1Temp">-</span> °C</span>
                </div>
            </div>

            <!-- 电池2状态 -->
            <div class="battery-container">
                <div class="battery-title">电池 PACK2</div>
                <div class="battery-bar">
                    <div id="battery2Level" class="battery-level"></div>
                    <div id="battery2Text" class="battery-text">0%</div>
                </div>
                <div class="battery-info">
                    <span>电压: <span id="battery2Voltage">-</span> V</span>
                    <span>电流: <span id="battery2Current">-</span> A</span>
                    <span>温度: <span id="battery2Temp">-</span> °C</span>
                </div>
            </div>
        </div>

        <!-- 控制区域 -->
        <div class="panel">
            <h2 id="access">机器人控制 · 持续移动时请使用停止键</h2>
            <div class="control-section">
                <!-- 底盘控制（菱形布局） -->
                <div class="control-column">
                    <h3>底盘控制</h3>
                    <div class="base-controls">
                        <!-- 第一行：前进按钮 -->
                        <div class="base-controls-row">
                            <div></div>
                            <button onclick="toggleBaseControl('forward')">前进</button>
                            <div></div>
                        </div>
                        <!-- 第二行：左转、停止、右转按钮 -->
                        <div class="base-controls-row">
                            <button onclick="toggleBaseControl('left')">左转</button>
                            <button class="stop" onclick="controlBase('stop')">停止</button>
                            <button onclick="toggleBaseControl('right')">右转</button>
                        </div>
                        <!-- 第三行：后退按钮 -->
                        <div class="base-controls-row">
                            <div></div>
                            <button onclick="toggleBaseControl('backward')">后退</button>
                            <div></div>
                        </div>
                    </div>
                    <!-- 速度指令显示 -->
                    <div class="control-group">
                        <h4>速度指令</h4>
                        <div style="font-size: 14px; margin: 8px 0;">
                            <span>线速度: <span id="currentLinearSpeed" class="status">0.0</span> m/s</span><br>
                            <span>角速度: <span id="currentAngularSpeed" class="status">0.0</span> rad/s</span>
                        </div>
                    </div>

                    <!-- 速度限制 -->
                    <div class="control-group">
                        <h4>速度限制</h4>
                        <label>线速度: <input type="number" id="linearSpeed" min="0" max="2.0" step="0.1" value="0.5"> m/s</label>
                        <span style="font-size: 12px; color: #666; margin-left: 5px;">(范围: 0-2.0 m/s, 最佳: 0.5 m/s)</span><br>
                        <label>角速度: <input type="number" id="angularSpeed" min="0" max="3.0" step="0.1" value="0.3"> rad/s</label>
                        <span style="font-size: 12px; color: #666; margin-left: 5px;">(范围: 0-3.0 rad/s, 最佳: 0.3 rad/s)</span><br>
                        <button onclick="setSpeedLimit()">设置限制</button>
                    </div>
                </div>

                <!-- 升降机控制 -->
                <div class="control-column">
                    <h3>升降机控制</h3>
                    <div class="control-group" style="text-align: center;">
                        <button onclick="controlLift('up')" style="font-size: 18px; padding: 16px 32px;">上升</button>
                        <div style="margin: 15px 0;">
                            <button class="stop" onclick="controlLift('stop')" style="font-size: 16px; padding: 12px 24px;">停止</button>
                        </div>
                        <button onclick="controlLift('down')" style="font-size: 18px; padding: 16px 32px;">下降</button>
                    </div>
                    <!-- 当前位置显示 -->
                    <div class="control-group">
                        <h4>当前位置</h4>
                        <div style="font-size: 14px; margin: 8px 0;">
                            <span>当前位置: <span id="currentLiftPosition" class="status">0.0</span></span><br>
                            <span>目标位置: <span id="targetLiftPosition" class="status">0.0</span></span>
                        </div>
                    </div>

                    <!-- 目标位置控制 -->
                    <div class="control-group">
                        <h4>目标位置控制</h4>
                        <div style="margin: 8px 0;">
                            <label>目标位置: <input type="number" id="liftTargetInput" min="-0.995" max="0.005" step="0.001" value="0.0"></label>
                            <button onclick="setLiftTargetPosition()" style="margin-left: 8px;">设置位置</button>
                        </div>
                        <div style="font-size: 12px; color: #666; margin-top: 4px;">
                            位置范围: -0.995 到 0.005
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- 云台控制 -->
        <div class="panel">
            <h2>云台控制</h2>
            <div class="control-group" style="text-align: center;">
                <button onclick="gimbalSelfCheck()" style="font-size: 16px; padding: 16px 32px; background-color: #9b59b6; margin: 20px 0;">
                    云台自检
                </button>
                <p style="color: #666; font-size: 14px;">点击执行云台自检，将向串口发送自检命令</p>
            </div>
        </div>

        <!-- LED控制（网格布局） -->
        <div class="panel">
            <h2>LED灯带控制</h2>
            <div class="led-grid">
                <button class="led-button" onclick="controlLED(1)">绿色呼吸</button>
                <button class="led-button" onclick="controlLED(2)">绿色常亮</button>
                <button class="led-button" onclick="controlLED(3)">1,4流水灯</button>
                <button class="led-button" onclick="controlLED(4)">2,3流水灯</button>
                <button class="led-button" onclick="controlLED(5)">1,3跑马灯</button>
                <button class="led-button" onclick="controlLED(6)">2,4跑马灯</button>
                <button class="led-button" onclick="controlLED(7)">蓝灯闪烁</button>
                <button class="led-button" onclick="controlLED(8)">红色灯常亮</button>
                <button class="led-button" onclick="controlLED(9)">红色灯闪烁</button>
                <button class="led-button" onclick="controlLED(10)">黄色灯常亮</button>
                <button class="led-button" onclick="controlLED(11)">黄色灯闪烁</button>
                <button class="led-button" onclick="controlLED(12)">白色灯常亮</button>
                <button class="led-button" onclick="controlLED(13)">绿色灯闪烁</button>
                <button class="led-button" onclick="controlLED(14)">天蓝色灯常亮</button>
                <button class="led-button" onclick="controlLED(15)">紫色灯常亮</button>
                <button class="led-button" onclick="controlLED(16)">灭灯</button>
            </div>
        </div>
    </div>

    <script>
        // API基础URL
        const API_BASE_URL = window.location.origin;

        // 当前活动的移动方向
        let activeDirection = null;

        // 底盘控制
        function controlBase(direction) {
            if (direction === "stop") activeDirection = null;
            let endpoint;
            switch(direction) {
                case 'forward': endpoint = '/base/forward'; break;
                case 'backward': endpoint = '/base/backward'; break;
                case 'left': endpoint = '/base/left'; break;
                case 'right': endpoint = '/base/right'; break;
                case 'stop': endpoint = '/base/stop'; break;
            }

            fetch(API_BASE_URL + endpoint, { method: 'POST' })
                .then(response => response.json())
                .then(data => console.log(data))
                .catch(error => console.error('Error:', error));
        }

        // 点击切换底盘控制
        function toggleBaseControl(direction) {
            if (activeDirection === direction) {
                // 如果当前方向是活动的，停止移动
                controlBase('stop');
                activeDirection = null;
            } else {
                // 如果当前方向不是活动的，开始移动
                controlBase(direction);
                activeDirection = direction;
            }
        }

        // 速度限制
        function setSpeedLimit() {
            const linear = parseFloat(document.getElementById('linearSpeed').value);
            const angular = parseFloat(document.getElementById('angularSpeed').value);

            fetch(API_BASE_URL + '/base/speed_limit', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ linear: linear, angular: angular })
            })
            .then(response => response.json())
            .then(data => console.log('速度限制设置成功:', data))
            .catch(error => console.error('Error:', error));
        }

        // 更新当前状态显示
        function updateStatus() {
            fetch(API_BASE_URL + '/robot/status')
                .then(response => response.json())
                .then(data => {
                    // 更新速度显示
                    document.getElementById('currentLinearSpeed').textContent = data.linear_speed ? data.linear_speed.toFixed(2) : '0.00';
                    document.getElementById('currentAngularSpeed').textContent = data.angular_speed ? data.angular_speed.toFixed(2) : '0.00';

                    // 更新升降机位置显示
                    document.getElementById('currentLiftPosition').textContent = data.lift_position == null ? "无反馈" : data.lift_position.toFixed(3);
                    document.getElementById('targetLiftPosition').textContent = data.lift_target_position ? data.lift_target_position.toFixed(3) : '0.000';
                })
                .catch(error => console.error('Error:', error));
        }

        // 定期更新状态显示
        setInterval(updateStatus, 100);

        // 设置升降机目标位置
        function setLiftTargetPosition() {
            const position = parseFloat(document.getElementById('liftTargetInput').value);
            if (isNaN(position)) {
                alert('请输入有效的位置值');
                return;
            }

            fetch(API_BASE_URL + '/lift/set_position', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ position: position })
            })
            .then(response => response.json())
            .then(data => {
                console.log('目标位置设置成功:', data);
                // 更新目标位置显示
                if (data.target_position !== undefined) {
                    document.getElementById('targetLiftPosition').textContent = data.target_position.toFixed(3);
                }
            })
            .catch(error => {
                console.error('Error:', error);
                alert('设置目标位置失败');
            });
        }

        // 升降机控制
        function controlLift(direction) {
            let endpoint;
            switch(direction) {
                case 'up': endpoint = '/lift/up'; break;
                case 'down': endpoint = '/lift/down'; break;
                case 'stop': endpoint = '/lift/stop'; break;
            }

            fetch(API_BASE_URL + endpoint, { method: 'POST' })
                .then(response => response.json())
                .then(data => console.log(data))
                .catch(error => console.error('Error:', error));
        }

        // LED控制
        function controlLED(statusFlag) {
            fetch(API_BASE_URL + '/led/control', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ status_flag: statusFlag })
            })
            .then(response => response.json())
            .then(data => console.log('LED控制成功:', data))
            .catch(error => console.error('Error:', error));
        }

        // 云台自检
        function gimbalSelfCheck() {
            fetch(API_BASE_URL + '/gimbal/self_check', {
                method: 'POST'
            })
            .then(response => {
                if (!response.ok) {
                    throw new Error('响应错误');
                }
                return response.json();
            })
            .then(data => {
                console.log('云台已应答自检请求:', data);
                alert('云台已应答自检请求');
            })
            .catch(error => {
                console.error('云台自检执行失败:', error);
                alert('云台自检执行失败');
            });
        }

        // 更新电池状态
        function updateBatteryStatus() {
            fetch(API_BASE_URL + '/battery/status')
                .then(response => response.json())
                .then(data => {
                    // 更新电池1状态
                    updateBattery(1, data.pack1);
                    // 更新电池2状态
                    updateBattery(2, data.pack2);
                })
                .catch(error => console.error('Error:', error));
        }

        // 更新单个电池状态
        function updateBattery(batteryId, batteryData) {
            // 设置电量百分比和进度条
            const soc = batteryData.soc || 0;
            const levelElement = document.getElementById(`battery${batteryId}Level`);
            const textElement = document.getElementById(`battery${batteryId}Text`);

            // 设置进度条宽度
            levelElement.style.width = `${soc}%`;
            // 设置电量文本
            textElement.textContent = `${soc}%`;

            // 根据电量设置颜色
            levelElement.className = 'battery-level';
            if (soc > 70) {
                levelElement.classList.add('high');
            } else if (soc > 40) {
                levelElement.classList.add('medium');
            } else if (soc > 20) {
                levelElement.classList.add('low');
            } else {
                levelElement.classList.add('critical');
            }

            // 更新详细信息
            document.getElementById(`battery${batteryId}Voltage`).textContent = batteryData.voltage.toFixed(2);
            document.getElementById(`battery${batteryId}Current`).textContent = batteryData.current.toFixed(2);
            document.getElementById(`battery${batteryId}Temp`).textContent = batteryData.temperature.toFixed(1);
        }

        // 更新系统状态
        function updateSystemStatus() {
            document.getElementById('connectionStatus').textContent = '已连接';
            document.getElementById('rosStatus').textContent = '已初始化';
        }

        // 初始化
        window.onload = function() {
            if (!MANUAL_ACCESS) {
                document.getElementById('access').textContent = '只读状态 · 手动控制已禁用';
                document.querySelectorAll('button,input').forEach(el => el.disabled = true);
            }
            updateSystemStatus();

            // 每秒更新电池状态
            setInterval(updateBatteryStatus, 1000);
        };
    </script>
</body>
</html>
    """
    return html_content.replace("MANUAL_ACCESS", "true" if MOTION_ENABLED else "false")

# 启动机器人控制器
if __name__ == '__main__':
    # 启动Web服务器
    print("启动机器人控制服务器...")

    uvicorn.run(app, host=os.environ["TOOLS_BIND"], port=8001)
