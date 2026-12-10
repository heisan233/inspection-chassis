EtherCAT 驱动  ROS2  堆栈
==========================

`EtherCAT <https://www.ethercat.org/default.htm>`_ 提供系统之间可靠实时通信的应用程序,因此是通用的工业标准。为了简化使用EtherCAT模块的新应用程序的 development/deployment ,该堆栈允许将其与 `ros2_control <https://github.com/ros-controls/ros2_control>`_。这个驱动程序提出了一种通用的方法,可以使用参数文件定义的基于EtherCAT模块的硬件接口进行参数化和组装。

**GitHub 项目仓库 :** `ethercat_driver_ros2 <https://github.com/ICube-Robotics/ethercat_driver_ros2>`_

.. toctree::
  :maxdepth: 1
  :caption: 快速入门
  :glob:

  quickstart/installation
  quickstart/configuration
  quickstart/usage

.. toctree::
  :maxdepth: 1
  :caption: 用户指南
  :glob:

  user_guide/config_generic_slave
  user_guide/config_cia402_drive
  user_guide/config_use_case_motor_with_gear_box
  user_guide/sdo_async_com

.. toctree::
  :maxdepth: 1
  :caption: 开发指南
  :glob:

  developer_guide/coe
  developer_guide/cia402_drive
  developer_guide/new_plugin
  API 参考 <https://ICube-Robotics.github.io/ethercat_driver_ros2/api/>
