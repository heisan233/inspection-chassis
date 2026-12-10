string agv_id
string current_state  # 如："IDLE", "MOVING", "ERROR"
geometry_msgs/Point current_position
float32 current_theta
string last_order_id  # 最后执行的订单ID
