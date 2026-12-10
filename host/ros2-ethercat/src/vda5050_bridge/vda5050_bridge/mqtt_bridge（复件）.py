import threading
from geometry_msgs.msg import Twist, PoseWithCovarianceStamped, Point
import math
import rclpy
from rclpy.node import Node
import paho.mqtt.client as mqtt
import json
from vda5050_msgs.msg import Order, State
import time

class MqttBridge(Node):
    def __init__(self):
        super().__init__('vda5050_mqtt_bridge')
       
        # 1. 状态跟踪变量
        self.last_published_state = "idle"
        self.last_published_order_id = ""  
        self.pending_order = None
        self.mqtt_client_lock = threading.Lock()  # 使用标准线程锁
        
        # 2. AGV身份标识
        self.declare_parameter("agv_id", "ok3576_agv")
        self.agv_id = self.get_parameter("agv_id").get_parameter_value().string_value
        self.get_logger().info(f"当前AGV ID: {self.agv_id} (仅处理匹配此ID的任务)")
        
        # 3. 运动控制发布者
        self.vel_pub = self.create_publisher(Twist, "/cmd_vel", 1)
        self.get_logger().debug("Created cmd_vel publisher (topic: /cmd_vel, QoS=1)")

        # 4. 位置与姿态订阅
        self.current_x = 0.0
        self.current_y = 0.0
        self.current_theta = 0.0
        self.odom_sub = self.create_subscription(
            PoseWithCovarianceStamped,
            "/amcl_pose",
            self.odom_callback,
            1
            # 移除回调分组参数
        )
        
        # 5. 控制参数
        self.declare_parameter("max_linear_vel", 0.3)
        self.declare_parameter("goal_tolerance", 0.1)
        self.declare_parameter("control_gain", 0.5)
        self.max_linear_vel = self.get_parameter("max_linear_vel").get_parameter_value().double_value
        self.goal_tolerance = self.get_parameter("goal_tolerance").get_parameter_value().double_value
        self.control_gain = self.get_parameter("control_gain").get_parameter_value().double_value
        
        # 6. 控制定时器
        self.control_timer = self.create_timer(
            0.1, 
            self.control_callback
            # 移除回调分组参数
        )
        self.target_reached = False
        self.target_x = 0.0
        self.target_y = 0.0
        self.target_theta = 0.0
        self.current_order_id = ""
        self.last_vel = Twist()
        
        # 7. 状态管理
        self.current_state = "idle"
        self.error_code = 0
        self.error_description = ""
        self.state_pub = self.create_publisher(
            State, 
            '/vda5050/state', 
            1
            # 移除回调分组参数
        )
        self.state_pub_timer = self.create_timer(
            1.0, 
            self.publish_ros_state
            # 移除回调分组参数
        )
        
        # 8. 订单处理
        self.order_sub = self.create_subscription(
            Order, 
            '/vda5050/order',
            self.order_callback, 
            1
            # 移除回调分组参数
        )
        self.mqtt_order_pub = self.create_publisher(
            Order, 
            '/vda5050/mqtt_order', 
            1
            # 移除回调分组参数
        )
        
        # 9. MQTT客户端配置
        self.declare_parameter("mqtt_broker", "localhost")
        self.declare_parameter("mqtt_port", 1883)
        self.mqtt_broker = self.get_parameter("mqtt_broker").get_parameter_value().string_value
        self.mqtt_port = self.get_parameter("mqtt_port").get_parameter_value().integer_value
        
        # 唯一客户端ID + 禁用clean_session
        self.mqtt_client = mqtt.Client(
            client_id=f"{self.agv_id}_bridge_{int(time.time())}",
            clean_session=False, 
            protocol=mqtt.MQTTv311
        )
        self.mqtt_client.reconnect_delay_set(min_delay=1, max_delay=10)
        self.mqtt_client.on_connect = self.on_mqtt_connect
        self.mqtt_client.on_message = self.on_mqtt_message
        self.mqtt_client.on_disconnect = self.on_mqtt_disconnect
        self.mqtt_client.on_log = self.on_mqtt_log
        
        # MQTT遗嘱消息
        will_msg = json.dumps({
            "agv_id": self.agv_id,
            "current_state": "disconnected",
            "timestamp": time.time()
        })
        self.mqtt_client.will_set(
            topic="agv/state",
            payload=will_msg,
            qos=1,
            retain=True
        )
        
        self.mqtt_connected = False
        self.mqtt_reconnect_timer = self.create_timer(
            5.0, 
            self.check_mqtt_connection
            # 移除回调分组参数
        )

        # 首次连接MQTT
        self.connect_mqtt()

        # 10. 订单去重与历史记录
        self.processed_order_ids = set()
        self.order_history = []
        self.max_history_size = 100
        self.order_expire_time = 3600  # 订单记录过期时间（1小时）
        
        self.get_logger().info("VDA5050 MQTT Bridge initialized successfully")

    def connect_mqtt(self):
        """MQTT连接逻辑，增加锁保护"""
        with self.mqtt_client_lock:
            if self.mqtt_connected or self.mqtt_client.is_connected():
                return
            
            try:
                self.mqtt_client.connect(self.mqtt_broker, self.mqtt_port, 60)
                self.mqtt_client.loop_start()
                self.get_logger().info(f"MQTT client connecting to {self.mqtt_broker}:{self.mqtt_port}")
            except Exception as e:
                self.mqtt_connected = False
                self.get_logger().error(f"MQTT连接失败，1秒后重试: {str(e)}")
                self.create_timer(1.0, self.connect_mqtt, once=True)

    def odom_callback(self, msg):
        """里程计数据处理，增加有效性校验"""
        try:
            # 校验数据有效性
            if math.isnan(msg.pose.pose.position.x) or math.isnan(msg.pose.pose.position.y):
                raise ValueError("里程计数据包含NaN")
            
            self.current_x = msg.pose.pose.position.x
            self.current_y = msg.pose.pose.position.y
            
            # 四元数转航向角
            orientation = msg.pose.pose.orientation
            x, y, z, w = orientation.x, orientation.y, orientation.z, orientation.w
            siny_cosp = 2 * (w * z + x * y)
            cosy_cosp = 1 - 2 * (y * y + z * z)
            self.current_theta = math.atan2(siny_cosp, cosy_cosp)
            
            # 限制日志频率
            if self.get_clock().now().nanoseconds % 1000000000 < 100000000:
                self.get_logger().debug(f"Updated position: x={self.current_x:.2f}, y={self.current_y:.2f}, theta={self.current_theta:.2f}")
            
            # 清除位置相关错误
            if self.error_code in [2001, 2002]:
                self.clear_error()
                
        except Exception as e:
            self.get_logger().error(f"里程计处理错误: {str(e)}")
            self.set_error(2001, f"里程计数据处理失败: {str(e)}")

    def control_callback(self):
        """运动控制逻辑，增加状态校验和加速度限制"""
        # 状态合法性校验
        valid_states = ["idle", "executing", "paused", "error", "goal_reached"]
        if self.current_state not in valid_states:
            self.get_logger().warn(f"无效状态: {self.current_state}，重置为idle")
            self.current_state = "idle"
            return

        # 暂停/错误状态处理
        if self.current_state in ["paused", "error"]:
            if not (self.last_vel.linear.x == 0 and self.last_vel.linear.y == 0 and self.last_vel.angular.z == 0):
                stop_vel = Twist()
                self.vel_pub.publish(stop_vel)
                self.last_vel = stop_vel
                self.get_logger().debug("发送停止指令（暂停/错误状态）")
            return

        # 无任务或已到达目标
        if not self.current_order_id or self.target_reached:
            if self.current_state not in ["idle", "goal_reached"]:
                self.current_state = "idle"
            if not (self.last_vel.linear.x == 0 and self.last_vel.linear.y == 0 and self.last_vel.angular.z == 0):
                stop_vel = Twist()
                self.vel_pub.publish(stop_vel)
                self.last_vel = stop_vel
            return

        # 更新状态为执行中
        if self.current_state != "executing":
            self.current_state = "executing"

        try:
            # 计算位置误差和距离
            err_x = self.target_x - self.current_x
            err_y = self.target_y - self.current_y
            distance_to_goal = math.hypot(err_x, err_y)

            # 到达目标处理
            if distance_to_goal < self.goal_tolerance:
                self.target_reached = True
                self.current_state = "goal_reached"
                self.get_logger().info(f"目标到达! 订单: {self.current_order_id}, 目标: ({self.target_x:.2f}, {self.target_y:.2f}), 当前: ({self.current_x:.2f}, {self.current_y:.2f})")
                
                # 发送停止指令
                if not (self.last_vel.linear.x == 0 and self.last_vel.linear.y == 0 and self.last_vel.angular.z == 0):
                    stop_vel = Twist()
                    self.vel_pub.publish(stop_vel)
                    self.last_vel = stop_vel
                
                # 记录订单历史
                self.order_history.append({
                    "order_id": self.current_order_id,
                    "status": "completed",
                    "timestamp": time.time()
                })
                self.trim_history()
                
                # MQTT上报目标到达
                with self.mqtt_client_lock:
                    if self.mqtt_connected:
                        reach_data = {
                            "order_id": self.current_order_id,
                            "agv_id": self.agv_id,
                            "status": "goal_reached",
                            "current_x": round(self.current_x, 2),
                            "current_y": round(self.current_y, 2),
                            "current_theta": round(self.current_theta, 2),
                            "distance_to_goal": round(distance_to_goal, 3),
                            "timestamp": time.time()
                        }
                        self.mqtt_client.publish("agv/state", json.dumps(reach_data), qos=1)
                        self.last_published_state = self.current_state
                        self.last_published_order_id = self.current_order_id
                return

            # 计算目标速度
            target_linear_x = min(self.max_linear_vel, max(-self.max_linear_vel, err_x * self.control_gain))
            target_linear_y = min(self.max_linear_vel, max(-self.max_linear_vel, err_y * self.control_gain))
            target_angular_z = 0.0
            
            # 朝向控制
            if abs(self.target_theta) > 0.01:
                theta_error = self.target_theta - self.current_theta
                theta_error = (theta_error + math.pi) % (2 * math.pi) - math.pi
                target_angular_z = min(1.0, max(-1.0, theta_error * 1.0))

            # 加速度限制
            accel_limit = 0.5  # m/s²
            dt = 0.1  # 控制周期
            delta_x = target_linear_x - self.last_vel.linear.x
            delta_y = target_linear_y - self.last_vel.linear.y
            delta_z = target_angular_z - self.last_vel.angular.z
            
            if abs(delta_x) > accel_limit * dt:
                target_linear_x = self.last_vel.linear.x + math.copysign(accel_limit * dt, delta_x)
            if abs(delta_y) > accel_limit * dt:
                target_linear_y = self.last_vel.linear.y + math.copysign(accel_limit * dt, delta_y)
            if abs(delta_z) > 1.0 * dt:
                target_angular_z = self.last_vel.angular.z + math.copysign(1.0 * dt, delta_z)

            # 构造速度指令
            vel_msg = Twist()
            vel_msg.linear.x = target_linear_x
            vel_msg.linear.y = target_linear_y
            vel_msg.angular.z = target_angular_z

            # 仅速度变化时发送
            if (vel_msg.linear.x != self.last_vel.linear.x or
                vel_msg.linear.y != self.last_vel.linear.y or
                vel_msg.angular.z != self.last_vel.angular.z):
                self.vel_pub.publish(vel_msg)
                self.last_vel = vel_msg
                self.get_logger().debug(f"速度指令: linear.x={vel_msg.linear.x:.2f}, linear.y={vel_msg.linear.y:.2f}, angular.z={vel_msg.angular.z:.2f}, 距离目标: {distance_to_goal:.2f}m")
                
        except Exception as e:
            self.get_logger().error(f"控制逻辑错误: {str(e)}")
            self.set_error(3001, f"运动控制失败: {str(e)}")
            # 出错时发送停止指令
            if not (self.last_vel.linear.x == 0 and self.last_vel.linear.y == 0 and self.last_vel.angular.z == 0):
                stop_vel = Twist()
                self.vel_pub.publish(stop_vel)
                self.last_vel = stop_vel

    def publish_ros_state(self):
        """状态发布逻辑，确保MQTT连接后同步状态"""
        try:
            # 强制输出日志，验证定时器是否触发
            self.get_logger().info(f"状态发布定时器触发：当前状态={self.current_state}，MQTT连接={self.mqtt_connected}")
            
            # 发布ROS 2状态消息
            state_msg = State()
            state_msg.agv_id = self.agv_id
            state_msg.current_state = self.current_state
            state_msg.current_position.x = self.current_x
            state_msg.current_position.y = self.current_y
            state_msg.current_position.z = 0.0
            state_msg.current_theta = self.current_theta
            state_msg.last_order_id = self.current_order_id if self.current_order_id else ""
            self.state_pub.publish(state_msg)

            # MQTT状态发布（强制每秒发布，确保覆盖遗嘱消息）
            with self.mqtt_client_lock:
                if self.mqtt_connected:
                    mqtt_state = {
                        "agv_id": self.agv_id,
                        "last_order_id": self.current_order_id,
                        "current_state": self.current_state,
                        "x": round(self.current_x, 2),
                        "y": round(self.current_y, 2),
                        "theta": round(self.current_theta, 2),
                        "velocity": {
                            "linear_x": round(self.last_vel.linear.x, 2),
                            "linear_y": round(self.last_vel.linear.y, 2),
                            "angular_z": round(self.last_vel.angular.z, 2)
                        },
                        "error_code": self.error_code,
                        "error_description": self.error_description,
                        "timestamp": time.time()
                    }
                    self.mqtt_client.publish("agv/state", json.dumps(mqtt_state), qos=1)
                    self.last_published_state = self.current_state
                    self.last_published_order_id = self.current_order_id
                    self.get_logger().debug(f"MQTT状态发布: AGV={self.agv_id}, 状态={self.current_state}")
                
                # 处理缓存订单
                if self.pending_order:
                    self.process_mqtt_order(self.pending_order)
                    self.pending_order = None
                
        except Exception as e:
            self.get_logger().error(f"状态发布错误: {str(e)}")

    def on_mqtt_connect(self, client, userdata, flags, rc):
        """MQTT连接成功回调"""
        if rc == 0:
            self.mqtt_connected = True
            self.get_logger().info("MQTT连接成功")
            # 订阅话题（带QoS=1确保消息可靠）
            client.subscribe("agv/order", qos=1)
            client.subscribe("agv/control", qos=1)
            # 连接后立即同步状态
            self.publish_ros_state()
            
            if self.error_code in [1001, 1002]:
                self.clear_error()
        else:
            self.mqtt_connected = False
            self.get_logger().error(f"MQTT连接失败，错误码: {rc}")
            self.set_error(1001, f"MQTT连接失败，错误码: {rc}")

    def on_mqtt_disconnect(self, client, userdata, rc):
        """MQTT断开回调"""
        self.mqtt_connected = False
        if rc != 0:
            self.get_logger().warn(f"MQTT意外断开连接，错误码: {rc}")
            self.set_error(1002, f"MQTT意外断开连接，错误码: {rc}")
        else:
            self.get_logger().info("MQTT正常断开连接")

    def on_mqtt_log(self, client, userdata, level, buf):
        """MQTT日志回调"""
        if self.get_logger().get_effective_level() <= 10:  # DEBUG级别
            self.get_logger().debug(f"MQTT log: {buf}")

    def check_mqtt_connection(self):
        """MQTT连接检查与重连"""
        if not self.mqtt_connected and not self.mqtt_client.is_connected():
            self.get_logger().info("尝试重连MQTT...")
            self.connect_mqtt()

    def on_mqtt_message(self, client, userdata, msg):
        """MQTT消息处理"""
        self.get_logger().debug(f"收到MQTT消息: 主题='{msg.topic}', 内容='{msg.payload.decode()[:50]}...'")
        try:
            if msg.topic == "agv/order":
                if self.mqtt_connected:
                    self.process_mqtt_order(msg.payload)
                else:
                    self.pending_order = msg.payload
                    self.get_logger().warn("MQTT未连接，缓存订单待处理")
            elif msg.topic == "agv/control":
                self.process_mqtt_control(msg.payload)
            else:
                self.get_logger().warn(f"未知MQTT主题: {msg.topic}")
                
        except Exception as e:
            self.get_logger().error(f"MQTT消息处理错误: {str(e)}")

    def process_mqtt_order(self, payload):
        """处理MQTT订单"""
        try:
            mqtt_data = json.loads(payload.decode('utf-8'))
            task_agv_id = mqtt_data.get("agv_id", "")
            
            # 过滤非当前AGV的任务
            if task_agv_id != self.agv_id:
                self.get_logger().debug(f"跳过MQTT任务：目标AGV_ID={task_agv_id}，当前AGV_ID={self.agv_id}")
                return

            # 构造ROS 2订单消息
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
            ros_order.is_prio = mqtt_data.get("is_prio", False)

            # 订单去重
            if ros_order.order_id in self.processed_order_ids:
                self.get_logger().info(f"MQTT订单 {ros_order.order_id} 已处理，跳过")
                return
            self.processed_order_ids.add(ros_order.order_id)

            # 发布到ROS 2
            self.mqtt_order_pub.publish(ros_order)
            self.get_logger().info(f"已转发MQTT订单 {ros_order.order_id} 到ROS 2")

            # 更新目标位置
            self.target_x = ros_order.goal_position.x
            self.target_y = ros_order.goal_position.y
            self.current_order_id = ros_order.order_id
            self.target_reached = False
            self.current_state = "executing"
            
            # 立即触发控制逻辑
            self.control_callback()
            
            # 记录历史
            self.order_history.append({
                "order_id": self.current_order_id,
                "status": "received",
                "timestamp": time.time()
            })
            self.trim_history()
            
        except json.JSONDecodeError:
            self.get_logger().error("MQTT订单消息格式错误（非JSON）")
            self.set_error(4002, "MQTT订单消息格式错误（非JSON）")
        except Exception as e:
            self.get_logger().error(f"MQTT订单处理错误: {str(e)}")
            self.set_error(4003, f"MQTT订单处理失败: {str(e)}")

    def process_mqtt_control(self, payload):
        """处理MQTT控制指令"""
        try:
            control_data = json.loads(payload.decode('utf-8'))
            control_agv_id = control_data.get("agv_id", "")
            
            if control_agv_id != self.agv_id:
                self.get_logger().debug(f"跳过MQTT控制指令：目标AGV_ID={control_agv_id}，当前AGV_ID={self.agv_id}")
                return

            command = control_data.get("command", "")
            if command == "pause":
                self.current_state = "paused"
                self.get_logger().info(f"收到暂停指令，当前状态: {self.current_state}")
            elif command == "resume":
                self.current_state = "executing"
                self.get_logger().info(f"收到继续指令，当前状态: {self.current_state}")
            elif command == "stop":
                self.current_state = "idle"
                self.current_order_id = ""
                self.target_reached = True
                stop_vel = Twist()
                self.vel_pub.publish(stop_vel)
                self.get_logger().info(f"收到停止指令，当前状态: {self.current_state}")
            elif command == "reset":
                self.reset_agv()
                self.get_logger().info(f"收到复位指令，当前状态: {self.current_state}")
            elif command == "clear_error":
                self.clear_error()
                self.get_logger().info("收到清除错误指令")
            else:
                self.get_logger().warn(f"未知控制指令: {command}")
        except json.JSONDecodeError:
            self.get_logger().error("MQTT控制消息格式错误（非JSON）")

    def order_callback(self, msg):
        """处理ROS 2订单"""
        if msg.agv_id != self.agv_id:
            self.get_logger().debug(f"跳过ROS 2任务：目标AGV_ID={msg.agv_id}，当前AGV_ID={self.agv_id}")
            return

        self.get_logger().info(f"收到ROS 2订单: ID={msg.order_id}, 目标=({msg.goal_position.x:.2f}, {msg.goal_position.y:.2f})")

        if msg.order_id in self.processed_order_ids:
            self.get_logger().info(f"ROS 2订单 {msg.order_id} 已处理，跳过")
            return
        self.processed_order_ids.add(msg.order_id)

        # 更新目标位置
        self.target_x = msg.goal_position.x
        self.target_y = msg.goal_position.y
        self.target_theta = msg.goal_theta
        self.current_order_id = msg.order_id
        self.target_reached = False
        self.current_state = "executing"
        
        # 立即触发控制
        self.control_callback()
        
        self.order_history.append({
            "order_id": self.current_order_id,
            "status": "received",
            "timestamp": time.time()
        })
        self.trim_history()
        
        # 转发到MQTT
        try:
            if not self.mqtt_connected:
                raise Exception("MQTT未连接，无法发布")

            mqtt_data = {
                "order_id": msg.order_id,
                "agv_id": self.agv_id,
                "version": msg.version,
                "x": round(msg.goal_position.x, 2),
                "y": round(msg.goal_position.y, 2),
                "theta": round(msg.goal_theta, 2),
                "is_prio": msg.is_prio,
                "status": "order_received",
                "timestamp": time.time()
            }

            max_retries = 2
            retry_count = 0
            publish_success = False

            while retry_count <= max_retries and not publish_success:
                with self.mqtt_client_lock:
                    result = self.mqtt_client.publish(
                        topic="agv/state",
                        payload=json.dumps(mqtt_data),
                        qos=1
                    )
                result.wait_for_publish(timeout=5.0)

                if result.rc == 0:
                    publish_success = True
                    self.get_logger().info(f"已转发ROS 2订单 {msg.order_id} 到MQTT, 重试次数={retry_count}")
                else:
                    retry_count += 1
                    self.get_logger().warn(f"MQTT发布失败 (rc={result.rc}), 重试次数={retry_count}/{max_retries}")
                    rclpy.sleep(0.5)

            if not publish_success:
                self.processed_order_ids.remove(msg.order_id)
                raise Exception(f"MQTT发布失败，已超过最大重试次数 {max_retries}")

        except Exception as e:
            if msg.order_id in self.processed_order_ids:
                self.processed_order_ids.remove(msg.order_id)
            self.get_logger().error(f"ROS 2订单转发到MQTT错误: {str(e)}")
            self.set_error(4001, f"订单转发失败: {str(e)}")

    def set_error(self, code, description):
        """设置错误状态"""
        self.error_code = code
        self.error_description = description
        self.current_state = "error"
        self.get_logger().error(f"错误 {code}: {description}")

    def clear_error(self):
        """清除错误状态"""
        if self.error_code != 0:
            self.error_code = 0
            self.error_description = ""
            self.current_state = "idle"
            self.get_logger().info("错误已清除")

    def reset_agv(self):
        """重置AGV状态"""
        stop_vel = Twist()
        self.vel_pub.publish(stop_vel)
        self.last_vel = stop_vel
        
        self.current_order_id = ""
        self.target_reached = True
        self.target_x = 0.0
        self.target_y = 0.0
        self.target_theta = 0.0
        self.clear_error()
        self.processed_order_ids.clear()
        
        self.get_logger().info("AGV已重置")

    def trim_history(self):
        """修剪订单历史（过期+超量）"""
        now = time.time()
        # 移除过期记录
        self.order_history = [
            entry for entry in self.order_history
            if now - entry["timestamp"] < self.order_expire_time
        ]
        # 限制最大数量
        if len(self.order_history) > self.max_history_size:
            self.order_history = self.order_history[-self.max_history_size:]

def main(args=None):
    """节点主函数"""
    rclpy.init(args=args)
    try:
        bridge = MqttBridge()
        # -------------------------- 关键修改：使用单线程执行器 --------------------------
        rclpy.spin(bridge)  # 替换多线程执行器为默认单线程
    except KeyboardInterrupt:
        bridge.get_logger().info("节点被用户终止 (Ctrl+C)")
    except Exception as e:
        if 'bridge' in locals():
            bridge.get_logger().fatal(f"节点发生致命错误: {str(e)}")
        else:
            print(f"节点初始化失败: {str(e)}")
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
    
