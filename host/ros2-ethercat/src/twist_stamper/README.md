# twist_stamper
ROS2 package for converting between Twist and TwistStamped messages.

包裹包含两个节点, `twist_stamper` 和 `twist_unstamper` 方便转换,

<a id="usage"></a>
## 使用方法

### twist_stamper

The `twist_stamper` 节点转换 `Twist` 信件发送至 `TwistStamped`专题和参数如下:

- `/cmd_vel_in` - 一个 `Twist`  要听的话题
- `/cmd_vel_out` - 一个 `TwistStamped` 拟公布的专题
- `frame_id` - 输出框架  ID  的参数值(默认) `''`)

 例如,如果您有一个节点,比如: `teleop_twist_joy` 出版情况a `Twist` 专题信息 `/cmd_vel` 和东西期待一个 `TwistStamped` 信件在 `my_frame` 框架打开 `/my_node/cmd_vel`  您将使用以下命令:


```ros2 run twist_stamper twist_stamper --ros-args -r cmd_vel_in:=cmd_vel -r cmd_vel_out:=my_node/cmd_vel -p frame_id:=my_frame```

If unsure, leave `frame_id` empty.


### twist_unstamper

The `twist_unstamper` node converts `TwistStamped` messages to `Twist`. The topics and parameters are:

- `/cmd_vel_in` - A `TwistStamped` topic to listen on
- `/cmd_vel_out` - A `Twist` topic to publish

For example, if you had a node publishing a `TwistStamped` message on the topic `/cmd_vel_stamped` and something expecting a `Twist` message on `/my_node/cmd_vel` you would use the following command:


```ros2 run twist_stamper twist_unstamper --ros-args -r cmd_vel_in:=cmd_vel_stamped -r cmd_vel_out:=my_node/cmd_vel```