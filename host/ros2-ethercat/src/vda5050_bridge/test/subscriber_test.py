import rclpy
from rclpy.node import Node
from vda5050_msgs.msg import Order

class OrderSubscriber(Node):
    def __init__(self):
        super().__init__('order_subscriber_test')
        self.subscription = self.create_subscription(
            Order,
            '/agv/order',
            self.listener_callback,
            10)
        self.subscription  # 防止未使用变量警告

    def listener_callback(self, msg):
        self.get_logger().info(f"收到订单: ID={msg.order_id}, AGV={msg.agv_id}")

def main(args=None):
    rclpy.init(args=args)
    order_subscriber = OrderSubscriber()
    rclpy.spin(order_subscriber)
    order_subscriber.destroy_node()
    rclpy.shutdown()

if __name__ == '__main__':
    main()
