import threading
import os
import json
import time
import math
from enum import Enum
from dataclasses import dataclass
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.exceptions import ParameterNotDeclaredException
from rcl_interfaces.msg import SetParametersResult
from geometry_msgs.msg import Twist, PoseWithCovarianceStamped, Point
from vda5050_msgs.msg import Order, State
import paho.mqtt.client as mqtt
import rclpy


# -------------------------- 1. 全局枚举与数据类定义 --------------------------
class ErrorCode(Enum):
    MQTT_CONNECT_FAILED = 1001       # MQTT连接失败
    MQTT_DISCONNECT = 1002           # MQTT意外断开
    ODOMETRY_DATA_INVALID = 2001     # 里程计数据无效
    ODOMETRY_PROCESS_FAILED = 2002   # 里程计处理异常
    MOTION_CONTROL_FAILED = 3001     # 运动控制逻辑错误
    ORDER_FORWARD_FAILED = 4001      # ROS2订单转发MQTT失败
    MQTT_ORDER_FORMAT_ERR = 4002     # MQTT订单格式错误
    MQTT_ORDER_PROCESS_ERR = 4003    # MQTT订单处理错误


@dataclass
class AgvState:
    x: float = 0.0
    y: float = 0.0
    theta: float = 0.0
    current_state: str = "idle"
    order_id: str = ""
    last_vel: Twist = Twist()
    error_code: int = 0
    error_desc: str = ""


# -------------------------- 2. 核心节点类 --------------------------
class MqttBridge(Node):
    def __init__(self):
        super().__init__('vda5050_mqtt_bridge')
        
        # 基础状态管理
        self.agv_state = AgvState()
        self.mqtt_client_lock = threading.Lock()
        self.pending_order = None
        self.log_counter = 0
        
        # 订单持久化
        self.processed_order_ids = self._load_processed_orders()
        self.order_history = []
        self.max_history_size = 100
        self.order_expire_time = 3600  # 1小时过期
        
        # 参数配置
        self._declare_all_parameters()
        self._load_parameters()
        self.add_on_set_parameters_callback(self._on_params_changed)

        # ROS2通信初始化
        self.vel_pub = self.create_publisher(Twist, "/cmd_vel", 1)
        self._init_odom_subscriber()
        self.state_pub = self.create_publisher(State, '/vda5050/state', 1)
        self.state_pub_timer = self.create_timer(1.0, self._publish_ros_state)
        self.order_sub = self.create_subscription(Order, '/vda5050/order', self._order_callback, 1)
        self.mqtt_order_pub = self.create_publisher(Order, '/vda5050/mqtt_order', 1)

        # 运动控制变量
        self.control_timer = self.create_timer(0.1, self._control_callback)
        self.target_reached = False
        self.target_x = 0.0
        self.target_y = 0.0
        self.target_theta = 0.0

        # MQTT客户端
        self.mqtt_client = self._init_mqtt_client()
        self.mqtt_connected = False
        self.mqtt_reconnect_timer = self.create_timer(5.0, self._check_mqtt_connection)
        self.mqtt_heartbeat_timer = self.create_timer(30.0, self._mqtt_heartbeat)
        self._connect_mqtt()

        self.get_logger().info(f"初始化完成 | AGV_ID: {self.agv_id} | MQTT: {self.mqtt_broker}:{self.mqtt_port}")

    # -------------------------- 参数管理 --------------------------
    def _declare_all_parameters(self):
        param_configs = [
            ("agv_id", "ok3576_agv", "AGV唯一标识"),
            ("max_linear_vel", 0.3, "最大线速度(m/s)"),
            ("goal_tolerance", 0.1, "目标容忍度(m)"),
            ("control_gain", 0.5, "控制增益"),
            ("mqtt_broker", "localhost", "MQTT Broker地址"),
            ("mqtt_port", 1883, "MQTT端口"),
            ("odom_topic_type", "PoseWithCovarianceStamped", "里程计消息类型"),
            ("odom_topic", "/amcl_pose", "里程计话题")
        ]

        for name, default, desc in param_configs:
            try:
                self.declare_parameter(name, default)
            except ParameterNotDeclaredException as e:
                self.get_logger().warn(f"参数声明警告: {e}")

    def _load_parameters(self):
        self.agv_id = self.get_parameter("agv_id").get_parameter_value().string_value
        self.max_linear_vel = self.get_parameter("max_linear_vel").get_parameter_value().double_value
        self.goal_tolerance = self.get_parameter("goal_tolerance").get_parameter_value().double_value
        self.control_gain = self.get_parameter("control_gain").get_parameter_value().double_value
        self.mqtt_broker = self.get_parameter("mqtt_broker").get_parameter_value().string_value
        self.mqtt_port = self.get_parameter("mqtt_port").get_parameter_value().integer_value
        self.odom_topic_type = self.get_parameter("odom_topic_type").get_parameter_value().string_value
        self.odom_topic = self.get_parameter("odom_topic").get_parameter_value().string_value

    def _on_params_changed(self, params):
        result = SetParametersResult(successful=True)
        for param in params:
            if param.name == "max_linear_vel":
                self.max_linear_vel = param.value
                self.get_logger().info(f"更新最大线速度: {self.max_linear_vel}")
            elif param.name == "goal_tolerance":
                self.goal_tolerance = param.value
                self.get_logger().info(f"更新目标容忍度: {self.goal_tolerance}")
            elif param.name in ["mqtt_broker", "mqtt_port"]:
                self._load_parameters()
                self._reconnect_mqtt()
        return result

    # -------------------------- 里程计处理 --------------------------
    def _init_odom_subscriber(self):
        if self.odom_topic_type == "Odometry":
            from nav_msgs.msg import Odometry
            self.odom_sub = self.create_subscription(
                Odometry, self.odom_topic, self._odom_callback_odometry, 1
            )
        else:
            self.odom_sub = self.create_subscription(
                PoseWithCovarianceStamped, self.odom_topic, self._odom_callback_pose, 1
            )

    def _odom_callback_pose(self, msg):
        self._process_odom_data(
            x=msg.pose.pose.position.x,
            y=msg.pose.pose.position.y,
            orientation=msg.pose.pose.orientation
        )

    def _odom_callback_odometry(self, msg):
        self._process_odom_data(
            x=msg.pose.pose.position.x,
            y=msg.pose.pose.position.y,
            orientation=msg.pose.pose.orientation
        )

    def _process_odom_data(self, x, y, orientation):
        try:
            if math.isnan(x) or math.isnan(y):
                raise ValueError("里程计数据包含NaN")

            self.agv_state.x = x
            self.agv_state.y = y

            # 四元数转航向角
            ox, oy, oz, ow = orientation.x, orientation.y, orientation.z, orientation.w
            siny_cosp = 2 * (ow * oz + ox * oy)
            cosy_cosp = 1 - 2 * (oy * oy + oz * oz)
            self.agv_state.theta = math.atan2(siny_cosp, cosy_cosp)

            # 日志频率控制
            self.log_counter += 1
            if self.log_counter % 10 == 0:
                self.get_logger().debug(
                    f"位置: x={self.agv_state.x:.2f}, y={self.agv_state.y:.2f}, theta={self.agv_state.theta:.2f}"
                )
                self.log_counter = 0

            # 清除里程计相关错误
            if self.agv_state.error_code in [2001, 2002]:
                self._clear_error()

        except Exception as e:
            self._set_error(ErrorCode.ODOMETRY_PROCESS_FAILED, f"处理失败: {str(e)}")

    # -------------------------- 运动控制 --------------------------
    def _control_callback(self):
        valid_states = ["idle", "executing", "paused", "error", "goal_reached"]
        if self.agv_state.current_state not in valid_states:
            self.get_logger().warn(f"无效状态 {self.agv_state.current_state} → 重置为idle")
            self.agv_state.current_state = "idle"
            return

        # 暂停/错误状态处理
        if self.agv_state.current_state in ["paused", "error"]:
            if not self._is_vel_zero():
                stop_vel = Twist()
                self.vel_pub.publish(stop_vel)
                self.agv_state.last_vel = stop_vel
            return

        # 无任务/目标到达处理
        if not self.agv_state.order_id or self.target_reached:
            if self.agv_state.current_state not in ["idle", "goal_reached"]:
                self.agv_state.current_state = "idle"
            if not self._is_vel_zero():
                stop_vel = Twist()
                self.vel_pub.publish(stop_vel)
                self.agv_state.last_vel = stop_vel
            return

        # 执行中状态处理
        self.agv_state.current_state = "executing"
        try:
            err_x = self.target_x - self.agv_state.x
            err_y = self.target_y - self.agv_state.y
            distance_to_goal = math.hypot(err_x, err_y)

            # 目标到达判断
            if distance_to_goal < self.goal_tolerance:
                self._handle_goal_reached()
                return

            # 计算速度指令
            target_vel = self._calculate_target_velocity(err_x, err_y)
            if not self._is_vel_equal(target_vel, self.agv_state.last_vel):
                self.vel_pub.publish(target_vel)
                self.agv_state.last_vel = target_vel

        except Exception as e:
            self._set_error(ErrorCode.MOTION_CONTROL_FAILED, f"控制错误: {str(e)}")
            if not self._is_vel_zero():
                stop_vel = Twist()
                self.vel_pub.publish(stop_vel)
                self.agv_state.last_vel = stop_vel

    def _calculate_target_velocity(self, err_x, err_y):
        target_vel = Twist()
        dt = 0.1  # 控制周期
        accel_limit = 0.5  # 线加速度限制

        # 基础速度计算
        target_vel.linear.x = min(self.max_linear_vel, max(-self.max_linear_vel, err_x * self.control_gain))
        target_vel.linear.y = min(self.max_linear_vel, max(-self.max_linear_vel, err_y * self.control_gain))

        # 朝向控制
        if abs(self.target_theta) > 0.01:
            theta_error = self.target_theta - self.agv_state.theta
            theta_error = (theta_error + math.pi) % (2 * math.pi) - math.pi
            target_vel.angular.z = min(1.0, max(-1.0, theta_error * 1.0))

        # 加速度限制
        delta_x = target_vel.linear.x - self.agv_state.last_vel.linear.x
        delta_y = target_vel.linear.y - self.agv_state.last_vel.linear.y
        delta_z = target_vel.angular.z - self.agv_state.last_vel.angular.z

        if abs(delta_x) > accel_limit * dt:
            target_vel.linear.x = self.agv_state.last_vel.linear.x + math.copysign(accel_limit * dt, delta_x)
        if abs(delta_y) > accel_limit * dt:
            target_vel.linear.y = self.agv_state.last_vel.linear.y + math.copysign(accel_limit * dt, delta_y)
        if abs(delta_z) > 1.0 * dt:
            target_vel.angular.z = self.agv_state.last_vel.angular.z + math.copysign(1.0 * dt, delta_z)

        return target_vel

    def _handle_goal_reached(self):
        self.target_reached = True
        self.agv_state.current_state = "goal_reached"
        self.get_logger().info(
            f"目标到达! 订单: {self.agv_state.order_id}, "
            f"目标: ({self.target_x:.2f}, {self.target_y:.2f}), "
            f"当前: ({self.agv_state.x:.2f}, {self.agv_state.y:.2f})"
        )

        # 发送停止指令
        stop_vel = Twist()
        self.vel_pub.publish(stop_vel)
        self.agv_state.last_vel = stop_vel

        # 记录历史
        self.order_history.append({
            "order_id": self.agv_state.order_id,
            "status": "completed",
            "timestamp": time.time()
        })
        self._trim_history()
        self._save_processed_orders()

        # MQTT上报
        with self.mqtt_client_lock:
            if self.mqtt_connected:
                reach_data = {
                    "order_id": self.agv_state.order_id,
                    "agv_id": self.agv_id,
                    "status": "goal_reached",
                    "x": round(self.agv_state.x, 2),
                    "y": round(self.agv_state.y, 2),
                    "timestamp": time.time()
                }
                self.mqtt_client.publish("agv/state", json.dumps(reach_data), qos=1)

    # -------------------------- 状态发布 --------------------------
    def _publish_ros_state(self):
        try:
            # 构建ROS状态消息
            state_msg = State()
            state_msg.agv_id = self.agv_id
            state_msg.current_state = self.agv_state.current_state
            state_msg.current_position.x = self.agv_state.x
            state_msg.current_position.y = self.agv_state.y
            state_msg.current_theta = self.agv_state.theta
            state_msg.last_order_id = self.agv_state.order_id
            # state_msg.error_code = self.agv_state.error_code
            # state_msg.error_description = self.agv_state.error_desc
            self.state_pub.publish(state_msg)

            # MQTT状态发布
            with self.mqtt_client_lock:
                if self.mqtt_connected:
                    mqtt_state = {
                        "agv_id": self.agv_id,
                        "state": self.agv_state.current_state,
                        "x": round(self.agv_state.x, 2),
                        "y": round(self.agv_state.y, 2),
                        "theta": round(self.agv_state.theta, 2),
                        "velocity": {
                            "linear_x": round(self.agv_state.last_vel.linear.x, 2),
                            "angular_z": round(self.agv_state.last_vel.angular.z, 2)
                        },
                        "error_code": self.agv_state.error_code,
                        "timestamp": time.time()
                    }
                    self.mqtt_client.publish("agv/state", json.dumps(mqtt_state), qos=1)

            # 处理缓存订单
            if self.pending_order:
                self._process_mqtt_order(self.pending_order)
                self.pending_order = None

        except Exception as e:
            self.get_logger().error(f"状态发布错误: {str(e)}")

    # -------------------------- MQTT通信 --------------------------
    def _init_mqtt_client(self):
        client_id = f"{self.agv_id}_bridge_{int(time.time())}"
        client = mqtt.Client(client_id=client_id, clean_session=False, protocol=mqtt.MQTTv311)
        client.reconnect_delay_set(min_delay=1, max_delay=10)
        client.on_connect = self._on_mqtt_connect
        client.on_message = self._on_mqtt_message
        client.on_disconnect = self._on_mqtt_disconnect
        client.on_log = self._on_mqtt_log

        # 遗嘱消息
        will_msg = json.dumps({
            "agv_id": self.agv_id,
            "state": "disconnected",
            "timestamp": time.time()
        })
        client.will_set(topic="agv/state", payload=will_msg, qos=1, retain=True)
        return client

    def _connect_mqtt(self):
        with self.mqtt_client_lock:
            if self.mqtt_connected or self.mqtt_client.is_connected():
                return
            
            try:
                self.mqtt_client.connect(self.mqtt_broker, self.mqtt_port, 60)
                self.mqtt_client.loop_start()
                self.get_logger().info(f"连接MQTT: {self.mqtt_broker}:{self.mqtt_port}")
            except Exception as e:
                self.mqtt_connected = False
                self.get_logger().error(f"MQTT连接失败: {str(e)}")
                self.create_timer(1.0, self._connect_mqtt, once=True)

    def _reconnect_mqtt(self):
        with self.mqtt_client_lock:
            if self.mqtt_client.is_connected():
                self.mqtt_client.disconnect()
                self.mqtt_client.loop_stop()
            self.mqtt_connected = False
        self._connect_mqtt()

    def _on_mqtt_connect(self, client, userdata, flags, rc):
        if rc == 0:
            self.mqtt_connected = True
            self.get_logger().info("MQTT连接成功")
            client.subscribe("agv/order", qos=1)
            client.subscribe("agv/control", qos=1)
            self._publish_ros_state()  # 同步状态
            if self.agv_state.error_code in [1001, 1002]:
                self._clear_error()
        else:
            self.mqtt_connected = False
            self._set_error(ErrorCode.MQTT_CONNECT_FAILED, f"连接失败，错误码: {rc}")

    def _on_mqtt_disconnect(self, client, userdata, rc):
        self.mqtt_connected = False
        if rc != 0:
            self.get_logger().warn(f"MQTT意外断开，错误码: {rc}")
            self._set_error(ErrorCode.MQTT_DISCONNECT, f"意外断开，错误码: {rc}")

    def _on_mqtt_message(self, client, userdata, msg):
        try:
            if msg.topic == "agv/order":
                if self.mqtt_connected:
                    self._process_mqtt_order(msg.payload)
                else:
                    self.pending_order = msg.payload
                    self.get_logger().warn("MQTT未连接，缓存订单")
            elif msg.topic == "agv/control":
                self._process_mqtt_control(msg.payload)
        except Exception as e:
            self.get_logger().error(f"MQTT消息处理错误: {str(e)}")

    def _mqtt_heartbeat(self):
        with self.mqtt_client_lock:
            if self.mqtt_connected:
                self.mqtt_client.publish(
                    "agv/heartbeat",
                    json.dumps({"agv_id": self.agv_id, "timestamp": time.time()}),
                    qos=0
                )

    def _check_mqtt_connection(self):
        if not self.mqtt_connected and not self.mqtt_client.is_connected():
            self.get_logger().info("尝试重连MQTT...")
            self._connect_mqtt()

    def _on_mqtt_log(self, client, userdata, level, buf):
        if self.get_logger().get_effective_level() <= 10:
            self.get_logger().debug(f"MQTT日志: {buf}")

    # -------------------------- 订单处理 --------------------------
    def _process_mqtt_order(self, payload):
        try:
            mqtt_data = json.loads(payload.decode('utf-8'))
            task_agv_id = mqtt_data.get("agv_id", "")
            
            if task_agv_id != self.agv_id:
                self.get_logger().debug(f"跳过其他AGV订单: {task_agv_id}")
                return

            # 构建ROS订单
            ros_order = Order()
            ros_order.order_id = mqtt_data.get("order_id", f"mqtt_auto_{int(time.time())}")
            ros_order.agv_id = task_agv_id
            ros_order.version = mqtt_data.get("version", "2.0")
            
            goal_pos = mqtt_data.get("goal_position", {})
            ros_order.goal_position = Point(
                x=goal_pos.get("x", 0.0),
                y=goal_pos.get("y", 0.0),
                z=goal_pos.get("z", 0.0)
            )
            self.target_theta = mqtt_data.get("goal_theta", 0.0)
            ros_order.goal_theta = self.target_theta

            # 去重检查
            if ros_order.order_id in self.processed_order_ids:
                self.get_logger().info(f"订单 {ros_order.order_id} 已处理，跳过")
                return
            self.processed_order_ids.add(ros_order.order_id)

            # 发布到ROS
            self.mqtt_order_pub.publish(ros_order)
            self.get_logger().info(f"转发MQTT订单到ROS: {ros_order.order_id}")

            # 更新目标
            self.target_x = ros_order.goal_position.x
            self.target_y = ros_order.goal_position.y
            self.agv_state.order_id = ros_order.order_id
            self.target_reached = False
            self.agv_state.current_state = "executing"
            self._control_callback()  # 立即执行控制
            self.order_history.append({
                "order_id": ros_order.order_id,
                "status": "received",
                "timestamp": time.time()
            })
            self._trim_history()
            self._save_processed_orders()

        except json.JSONDecodeError:
            self._set_error(ErrorCode.MQTT_ORDER_FORMAT_ERR, "订单格式非JSON")
        except Exception as e:
            self._set_error(ErrorCode.MQTT_ORDER_PROCESS_ERR, f"处理错误: {str(e)}")

    def _order_callback(self, msg):
        if msg.agv_id != self.agv_id:
            self.get_logger().debug(f"跳过其他AGV订单: {msg.agv_id}")
            return

        if msg.order_id in self.processed_order_ids:
            self.get_logger().info(f"订单 {msg.order_id} 已处理，跳过")
            return
        self.processed_order_ids.add(msg.order_id)

        # 更新目标
        self.target_x = msg.goal_position.x
        self.target_y = msg.goal_position.y
        self.target_theta = msg.goal_theta
        self.agv_state.order_id = msg.order_id
        self.target_reached = False
        self.agv_state.current_state = "executing"
        self._control_callback()

        # 记录历史
        self.order_history.append({
            "order_id": msg.order_id,
            "status": "received",
            "timestamp": time.time()
        })
        self._trim_history()

        # 转发到MQTT
        try:
            if not self.mqtt_connected:
                raise Exception("MQTT未连接")

            mqtt_data = {
                "order_id": msg.order_id,
                "agv_id": self.agv_id,
                "x": round(msg.goal_position.x, 2),
                "y": round(msg.goal_position.y, 2),
                "status": "order_received",
                "timestamp": time.time()
            }

            # 带重试的发布逻辑
            max_retries = 2
            for retry in range(max_retries + 1):
                with self.mqtt_client_lock:
                    result = self.mqtt_client.publish("agv/state", json.dumps(mqtt_data), qos=1)
                result.wait_for_publish(timeout=5.0)
                if result.rc == 0:
                    self.get_logger().info(f"转发ROS订单到MQTT: {msg.order_id}")
                    self._save_processed_orders()
                    return
                self.get_logger().warn(f"MQTT发布重试 {retry}/{max_retries}")
                time.sleep(0.5)

            raise Exception(f"超过最大重试次数 {max_retries}")

        except Exception as e:
            if msg.order_id in self.processed_order_ids:
                self.processed_order_ids.remove(msg.order_id)
            self._set_error(ErrorCode.ORDER_FORWARD_FAILED, f"转发失败: {str(e)}")

    def _process_mqtt_control(self, payload):
        try:
            control_data = json.loads(payload.decode('utf-8'))
            if control_data.get("agv_id", "") != self.agv_id:
                return

            command = control_data.get("command", "")
            if command == "pause":
                self.agv_state.current_state = "paused"
            elif command == "resume":
                self.agv_state.current_state = "executing"
            elif command == "stop":
                self.agv_state.current_state = "idle"
                self.agv_state.order_id = ""
                self.target_reached = True
                self.vel_pub.publish(Twist())
            elif command == "reset":
                self._reset_agv()
            elif command == "clear_error":
                self._clear_error()
            self.get_logger().info(f"执行控制指令: {command} → 状态: {self.agv_state.current_state}")
        except json.JSONDecodeError:
            self.get_logger().error("控制指令格式错误")

    # -------------------------- 错误与状态管理 --------------------------
    def _set_error(self, error_code: ErrorCode, description):
        self.agv_state.error_code = error_code.value
        self.agv_state.error_desc = description
        self.agv_state.current_state = "error"
        self.get_logger().error(f"错误 {error_code.value}: {description}")

    def _clear_error(self):
        if self.agv_state.error_code != 0:
            self.agv_state.error_code = 0
            self.agv_state.error_desc = ""
            self.agv_state.current_state = "idle"
            self.get_logger().info("错误已清除")

    def _reset_agv(self):
        # 停止运动
        stop_vel = Twist()
        self.vel_pub.publish(stop_vel)
        self.agv_state.last_vel = stop_vel
        
        # 重置状态
        self.agv_state.order_id = ""
        self.target_reached = True
        self.target_x = self.agv_state.x
        self.target_y = self.agv_state.y
        self.target_theta = self.agv_state.theta
        self._clear_error()
        self.processed_order_ids.clear()
        self.order_history = []
        self._save_processed_orders()

    # -------------------------- 订单历史管理 --------------------------
    def _trim_history(self):
        # 移除过期记录
        now = time.time()
        self.order_history = [
            entry for entry in self.order_history
            if now - entry["timestamp"] < self.order_expire_time
        ]
        # 限制最大数量
        if len(self.order_history) > self.max_history_size:
            self.order_history = self.order_history[-self.max_history_size:]

    def _load_processed_orders(self):
        """从文件加载已处理订单ID，避免重启后重复处理"""
        try:
            if os.path.exists("processed_orders.json"):
                with open("processed_orders.json", "r") as f:
                    return set(json.load(f))
        except Exception as e:
            self.get_logger().warn(f"加载订单历史失败: {str(e)}")
        return set()

    def _save_processed_orders(self):
        """保存已处理订单ID到文件"""
        try:
            with open("processed_orders.json", "w") as f:
                json.dump(list(self.processed_order_ids), f)
        except Exception as e:
            self.get_logger().warn(f"保存订单历史失败: {str(e)}")

    # -------------------------- 工具方法 --------------------------
    def _is_vel_zero(self):
        """判断速度是否为零"""
        return (self.agv_state.last_vel.linear.x == 0 and
                self.agv_state.last_vel.linear.y == 0 and
                self.agv_state.last_vel.angular.z == 0)

    def _is_vel_equal(self, vel1, vel2):
        """判断两个速度指令是否相同"""
        return (abs(vel1.linear.x - vel2.linear.x) < 1e-6 and
                abs(vel1.linear.y - vel2.linear.y) < 1e-6 and
                abs(vel1.angular.z - vel2.angular.z) < 1e-6)


# -------------------------- 主函数 --------------------------
def main(args=None):
    rclpy.init(args=args)
    try:
        bridge = MqttBridge()
        rclpy.spin(bridge)
    except KeyboardInterrupt:
        bridge.get_logger().info("用户终止 (Ctrl+C)")
    except Exception as e:
        if 'bridge' in locals():
            bridge.get_logger().fatal(f"致命错误: {str(e)}")
        else:
            print(f"初始化失败: {str(e)}")
    finally:
        if 'bridge' in locals():
            # 停止时发送停止指令
            stop_vel = Twist()
            bridge.vel_pub.publish(stop_vel)
            
            # 清理MQTT连接
            with bridge.mqtt_client_lock:
                bridge.mqtt_client.loop_stop()
                bridge.mqtt_client.disconnect()
            bridge.destroy_node()
        rclpy.shutdown()
        print("VDA5050 MQTT Bridge已停止")


if __name__ == '__main__':
    main()
    
