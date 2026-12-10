配置
=============

硬件接口与 EtherCAT 主站
---------------------------------------

EtherCAT驱动程序的设计方式使每个 EtherCAT 主站 在 :code:`ros2_control`  作为特定的硬件接口。此操作在 :code:`ros2_control` 描述文件,其中EtherCAT驱动程序作为硬件接口加载,并通过其 ID 链接到 EtherCAT 主站 :

.. code-block:: xml

  <ros2_control name="mySystem" type="system">
    <hardware>
      <plugin>ethercat_driver/EthercatDriver</plugin>
      <param name="master_id">0</param>
      <param name="control_frequency">100</param>
    </hardware>
  </ros2_control>

.. note:: 与目前执行的情况一样 :code:`ros2_control`  没有关于系统更新频率的信息,需要作为参数在此传递。仅需要包含使用  分布式时钟  的 EtherCAT 模块的系统。

以插件形式配置 EtherCAT 从站模块
---------------------------------

在这个驱动程序中,EtherCAT 从站模块被定义为: `Plugins <https://docs.ros.org/en/foxy/Tutorials/Pluginlib.html>`_ 并且可以在 :code:`ros2_control` 描述文件 :

.. code-block:: xml

  <ec_module name="ECModule">
    <plugin>ethercat_plugins/ECModule</plugin>
    <param name="alias">0</param>
    <param name="position">1</param>
  </ec_module>

.. note::  所有模块都有: :code:`alias` 和 :code:`position` 参数,在 EtherCAT Bus 地形中指定其地址。可以根据模块的目的指定其他参数。

EtherCAT 从站 模块插件分为两个版本:

* ** 一般插件** : 使用配置文件配置的通用模块执行, 目的是方便使用一般可用的设备。 对于大多数应用程序, 鼓励使用这些插件。
* **特定插件** :专用设备或专用功能的具体实施.

使用 EtherCAT 从站 模块创建组件
-----------------------------------------------

In :code:`ros2_control`  从控制器获取系统内部资源的途径是: `Hardware Resources <https://github.com/ros-controls/roadmap/blob/master/design_drafts/hardware_access.md>`_。为此 :code:`state_interface` 和 :code:`command_interface` 标记需要定义,并与模块的功能相关联。
此外,为了更好地了解整个系统,需要明确确定所使用的模块的目的,并将其分为以下几类:

* :code:`<joint>`:逻辑组件由至少一个具有读写能力的调动器激活.
* :code:`<sensor>`:逻辑组件从系统读取只读状态。
* :code:`<gpio>`: 一般用途的逻辑组件 IO 系统.

举个例子 :code:`gpio` 使用 2 EtherCAT  IO  模块构建的资源 :

.. code-block:: xml

  <gpio name="myGPIO">
    <command_interface name="dig_output.1"/>
    <command_interface name="dig_output.2"/>
    <state_interface name="ana_input.1"/>
    <state_interface name="ana_input.2"/>
    <ec_module name="EL3104">
      <plugin>ethercat_generic_plugins/GenericEcSlave</plugin>
      <param name="alias">0</param>
      <param name="position">0</param>
      <param name="slave_config">/path/to/EL3104_slave_config.yaml</param>
    </ec_module>
    <ec_module name="EL2008">
      <plugin>ethercat_generic_plugins/GenericEcSlave</plugin>
      <param name="alias">0</param>
      <param name="position">1</param>
      <param name="slave_config">/path/to/EL2008_slave_config.yaml</param>
    </ec_module>
  </gpio>

.. note:: 发送命令到 :code:`gpio` , 开发了通用控制器, 并可在此上找到 `branch <https://github.com/mcbed/ros2_controllers/tree/gpio_controllers_only>`_.
