CiA402 EtherCAT 汽车驱动器配置
=========================================

通用插件 :code:`EcCiA402Drive` 属于下列情况: :code:`GenericEcSlave` 符合 CiA402 (“驱动器和运动控制的 CANopen 设备配置”) 规范的允许特性。 :code:`slave_config` 文档,例如 :code:`GenericEcSlave`.

插件特性
---------------

* **推动国家过渡**: 运动驱动状态及其过渡的管理.
* **驱动错误重置**: 使用电动机驱动断层重置的管理 :code:`command_interface` " reset_fault ".
* **运作方式**: 管理多种循环运行模式 : 位置(8),速度(9),努力(10)和旋转(6),并有可能在它们之间切换.
* **默认位置**: 目标位置的管理在不受控制时进行.

配置选项
---------------------

除了该选项提供的配置选项外, :code:`GenericEcSlave`,则 :code:`EcCiA402Drive` 允许在 :code:`slave_config` file:

.. list-table::
  :widths: 15 35
  :header-rows: 1

  * - 配置旗帜
    - 说明
  * - :code:`auto_fault_reset`
    -  如果设置为 :code:`true` 驱动器执行自动断层重置; 如果设置为 :code:`false`,断层重置只在上升边缘(0 - > 1)上执行 :code:`command_interface` " reset_fault ".

Behavior
--------
以下是一些关于已执行的运动驱动行为逻辑的评论.

在启动配置良好的驱动器后,默认且没有故障,运动驱动模块自动带入状态 :code:`OPERATION_ENABLED` 。自动切换只有在 :code:`control_word` 命令接口要么缺失,要么设定为 :code:`NaN` 使得用户能够通过使用电动机发送相应的状态过渡值来控制电动机驱动器的状态机器 :code:`control_word` 命令接口。

电动机驱动器的默认运行模式可以设置在配置的 yaml 文件作为相应的  PDO  通道的默认值,也可以设定在 urdf 中使用 :code:`mode_of_operation` 参数 :code:`EcCiA402Drive` 如果两者都设定了,则urdf参数值将超过配置 yaml 文件的默认值。

为了防止发动机的意外移动,如果不受控制,在所有操作模式中发送到驱动器的默认目标位置总是最后读取位置。所以,发送很重要 :code:`NaN`  在位置命令界面中,当不控制运动位置时。这特别适用于在模式间切换时的情况。

使用方法
-----

Maxon  EPOS3  发动机潜水的示例配置 :

..  code-block:: yaml
  :linenos:

  # Configuration file for Maxon EPOS3 drive
  vendor_id: 0x000000fb
  product_id: 0x64400000
  assign_activate: 0x0300  # DC Synch register
  auto_fault_reset: false  # true = automatic fault reset, false = fault reset on rising edge command interface "reset_fault"
  sdo:  # sdo data to be transferred at drive startup
    - {index: 0x60C2, sub_index: 1, type: int8, value: 10} # Set interpolation time for cyclic modes to 10 ms
    - {index: 0x60C2, sub_index: 2, type: int8, value: -3} # Set base 10-3s
  rpdo:  # RxPDO = receive PDO Mapping
    - index: 0x1603
      channels:
        - {index: 0x6040, sub_index: 0, type: uint16, default: 0}  # Control word
        - {
            index: 0x607a,
            sub_index: 0,
            type: int32,
            command_interface: position,
            default: .nan}  # Target position
        - {index: 0x60ff, sub_index: 0, type: int32, default: 0}  # Target velocity
        - {index: 0x6071, sub_index: 0, type: int16, default: 0}  # Target torque
        - {index: 0x60b0, sub_index: 0, type: int32, default: 0}  # Offset position
        - {index: 0x60b1, sub_index: 0, type: int32, default: 0}  # Offset velocity
        - {index: 0x60b2, sub_index: 0, type: int16, default: 0}  # Offset torque
        - {index: 0x6060, sub_index: 0, type: int8, default: 8}  # Mode of operation
        - {index: 0x2078, sub_index: 1, type: uint16, default: 0}  # Digital Output Functionalities
        - {index: 0x60b8, sub_index: 0, type: uint16, default: 0}  # Touch Probe Function
  tpdo:  # TxPDO = transmit PDO Mapping
    - index: 0x1a03
      channels:
        - {index: 0x6041, sub_index: 0, type: uint16}  # Status word
        - {
            index: 0x6064,
            sub_index: 0,
            type: int32,
            state_interface: position
          }  # Position actual value
        - {
            index: 0x606c,
            sub_index: 0,
            type: int32,
            state_interface: velocity
          }  # Velocity actual value
        - {
            index: 0x6077,
            sub_index: 0,
            type: int16,
            state_interface: effort
          }  # Torque actual value
        - {index: 0x6061, sub_index: 0, type: int8}  # Mode of operation display
        - {index: 0x2071, sub_index: 1, type: int16}  # Digital Input Functionalities State
        - {index: 0x60b9, sub_index: 0, type: int16}  # Touch Probe Status
        - {index: 0x60ba, sub_index: 0, type: int32}  # Touch Probe Position 1 Positive Value
        - {index: 0x60bb, sub_index: 0, type: int32}  # Touch Probe Position 1 Negative Value

此配置可用于控制 a :code:`joint` 组件。这里是一个urdf 的示例 :code:`ros2_control` 使用此配置与 :code:`EcCiA402Drive` plugin:

.. code-block:: xml

  <ros2_control name="ec_single_axis" type="system">
      <hardware>
        <plugin>ethercat_driver/EthercatDriver</plugin>
        <param name="master_id">0</param>
        <param name="control_frequency">100</param>
      </hardware>

     <joint name="joint_0">
        <state_interface name="position"/>
        <state_interface name="velocity"/>
        <state_interface name="effort"/>
        <command_interface name="position"/>
        <command_interface name="reset_fault"/>
        <ec_module name="MAXON">
          <plugin>ethercat_generic_plugins/EcCiA402Drive</plugin>
          <param name="alias">0</param>
          <param name="position">0</param>
          <param name="mode_of_operation">8</param>
          <param name="slave_config">/path/to/maxon.yaml</param>
        </ec_module>
      </joint>
    </ros2_control>
