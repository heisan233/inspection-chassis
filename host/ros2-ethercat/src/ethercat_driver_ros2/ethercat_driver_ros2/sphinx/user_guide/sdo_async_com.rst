SDO 循环交换 ROS2 服务
========================================

服务数据对象( O)SDO)包含可以周期性交换的对象词典条目. SDO 用于发送和缓冲收到的数据。此通信是循环的,并依赖于通信周期中可用的带宽。此通信不是决定性的,最适合传输配置数据。

Services
--------

EtherCAT 驱动 ROS2 堆栈带有一个服务服务器,可以使用 EtherCAT 从站交换数据 ROS2 服务通过 SDO.
提供以下服务:

.. list-table::
  :header-rows: 1

  * - Service
    - Interface
    - 说明
  * - :code:`ethercat_manager/get_sdo`
    - :code:`ethercat_msgs::srv::GetSdo`
    -  从从站处读取数据 SDO 注册
  * - :code:`ethercat_manager/set_sdo`
    - :code:`ethercat_msgs::srv::SetSdo`
    - 给从站写数据 SDO 注册

Interfaces
----------

服务使用的接口定义如下:

+---------------+-------------------------------------+-------------------------------------+
|               | :code:`ethercat_msgs::srv::GetSdo`  | :code:`ethercat_msgs::srv::SetSdo`  |
+---------------+-------------------------------------+-------------------------------------+
| **Request**   | .. code-block:: shell               | .. code-block:: shell               |
|               |                                     |                                     |
|               |   int16 master_id                   |   int16 master_id                   |
|               |   uint16 slave_position             |   int16 slave_position              |
|               |   uint16 sdo_index                  |   uint16 sdo_index                  |
|               |   uint8 sdo_subindex                |   uint8 sdo_subindex                |
|               |   string sdo_data_type              |   string sdo_data_type              |
|               |                                     |   string sdo_value                  |
+---------------+-------------------------------------+-------------------------------------+
| **Response**  | .. code-block:: shell               | .. code-block:: shell               |
|               |                                     |                                     |
|               |   bool success                      |   bool success                      |
|               |   string sdo_return_message         |   string sdo_return_message         |
|               |   string sdo_return_value_string    |                                     |
|               |   float64 sdo_return_value          |                                     |
+---------------+-------------------------------------+-------------------------------------+

使用方法
-----

构建和源代码 :code:`ethercat_manager` 软件包和运行 :

.. code-block:: shell

  $ ros2 run ethercat_manager ethercat_sdo_srv_server
