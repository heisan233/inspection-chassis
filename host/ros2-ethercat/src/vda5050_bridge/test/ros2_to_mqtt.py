#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
import paho.mqtt.client as mqtt
import json
from vda5050_msgs.msg import Order

class Ros2MqttBridge(Node):
    def __init__(self):
        super().__init__('ros2_mqtt_bridge')
        
        # 配置参数（根据实际情况修改）
        self.declare_parameter('mqtt_broker', 'localhost')
        self.declare_parameter('mqtt_port', 1883)
        self.declare_parameter('mqtt_topic', 'ros2/vda5050/mqtt_order')
        self.declare_parameter('ros_topic', '/vda5050/mqtt_order')
        
        # 获取参数
        self.mqtt_broker = self.get_parameter('mqtt_broker').value
        self.mqtt_port = self.get_parameter('mqtt_port').value
        self.mqtt_topic = self.get_parameter('mqtt_topic').value
        self.ros_topic = self.get_parameter('ros_topic').value
        
        # 初始化MQTT客户端
        self.mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.mqtt_client.on_connect = self.on_mqtt_connect
        self.mqtt_client.on_disconnect = self.on_mqtt_disconnect
        
        # 连接MQTT broker
        try:
            self.mqtt_client.connect(self.mqtt_broker, self.mqtt_port, 60)
            self.mqtt_client.loop_start()  # 启动MQTT后台循环
        except Exception as e:
            self.get_logger().error(f"MQTT连接失败: {str(e)}")
        
        # 订阅ROS 2话题
        self.subscription = self.create_subscription(
            Order,
            self.ros_topic,
            self.ros_callback,
            10
        )
        
        self.get_logger().info(f"桥接节点已启动 (ROS话题: {self.ros_topic} → MQTT主题: {self.mqtt_topic})")

    # MQTT连接回调
    def on_mqtt_connect(self, client, userdata, flags, rc, properties):
        if rc == 0:
            self.get_logger().info(f"已连接到MQTT broker: {self.mqtt_broker}:{self.mqtt_port}")
        else:
            self.get_logger().error(f"MQTT连接失败，错误码: {rc}")

    # MQTT断开连接回调
    def on_mqtt_disconnect(self, client, userdata, rc, properties):
        if rc != 0:
            self.get_logger().warning(f"MQTT意外断开连接，错误码: {rc}")

    # ROS 2消息回调（转发到MQTT）
    def ros_callback(self, msg):
        if not self.mqtt_client.is_connected():
            self.get_logger().warning("MQTT未连接，无法转发消息")
            return
        
        # 转换ROS消息为JSON
        try:
            msg_json = json.dumps({
                "order_id": msg.order_id,
                "version": msg.version,
                "agv_id": msg.agv_id,
                "goal_position": {
                    "x": float(msg.goal_position.x),
                    "y": float(msg.goal_position.y),
                    "z": float(msg.goal_position.z)
                },
                "goal_theta": float(msg.goal_theta),
                "is_prio": bool(msg.is_prio)
            }, ensure_ascii=False)
            
            # 发布到MQTT
            result = self.mqtt_client.publish(self.mqtt_topic, msg_json)
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                self.get_logger().info(f"转发成功: {msg.order_id}")
            else:
                self.get_logger().error(f"MQTT发布失败，错误码: {result.rc}")
                
        except Exception as e:
            self.get_logger().error(f"消息转换失败: {str(e)}")

    # 节点关闭时清理资源
    def destroy_node(self):
        self.mqtt_client.loop_stop()
        self.mqtt_client.disconnect()
        super().destroy_node()

def main(args=None):
    rclpy.init(args=args)
    node = Ros2MqttBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()

