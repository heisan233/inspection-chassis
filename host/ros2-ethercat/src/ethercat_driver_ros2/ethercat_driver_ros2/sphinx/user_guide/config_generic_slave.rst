通用EtherCAT 从站配置
====================================

配置选项
---------------------

The :code:`GenericEcSlave` 允许在 :code:`slave_config` file:

.. list-table::
  :widths: 15 35
  :header-rows: 1

  * - 配置旗帜
    - 说明
  * - :code:`vendor_id`
    - 十六进制格式的供应商识别号 :code:`0x...`.
  * - :code:`product_id`
    - 十六进制格式的产品识别编号 :code:`0x...`.
  * - :code:`assign_activate`
    - 分布式时钟  十六进制格式的同步寄存器 :code:`0x...`。如果未使用,则删除或设置为 :code:`0x00`.
  * - :code:`sdo`
    - SDO 数据在驱动器启动时为配置目的进行传输.
  * - :code:`tpdo`
    - 传送 PDO 映射配置.
  * - :code:`rpdo`
    - 接收 PDO 映射配置.
  * - :code:`sm`
    - 同步管理器配置。

SDO 配置
~~~~~~~~~~~~~~~~~

Service Data Objects (SDO) are used to setup the module at startup. This is done only one during the activation phase.
Each SDO has the following configuration flags:

.. list-table::
  :widths: 15 35
  :header-rows: 1

  * - SDO flag
    - Description
  * - :code:`index`
    - SDO index in hexadecimal format :code:`0x...`.
  * - :code:`sub_index`
    - SDO sub-index in hexadecimal format :code:`0x...`.
  * - :code:`type`
    - SDO data type. Possible types: :code:`bool`, :code:`uint8`, :code:`int8`, :code:`uint16`, :code:`int16`, :code:`uint32`, :code:`uint32`, :code:`uint64`, :code:`uint64`, :code:`bitN` with N the number of bits required.
  * - :code:`value`
    - Value to be transferred to the module.

PDO mapping configuration
~~~~~~~~~~~~~~~~~~~~~~~~~

The :code:`tpdo` 和 :code:`rpdo` 处理数据对象( E)PDO绘图配置可以由多个部分组成 PDO 测绘学.
每一 PDO 绘图需要指定其登记册 :code:`index` 以及由 PDO 频道组成的配置.

PDO  频道配置
~~~~~~~~~~~~~~~~~~~~~~~~~

Each PDO Channel has the following configuration flags:

.. list-table::
  :widths: 15 35
  :header-rows: 1

  * - PDO Channel flag
    - Description
  * - :code:`index`
    - Channel index in hexadecimal format :code:`0x...`.
  * - :code:`sub_index`
    - Channel sub-index in hexadecimal format :code:`0x...`.
  * - :code:`type`
    - Channel data type. Possible types: :code:`bool`, :code:`uint8`, :code:`int8`, :code:`uint16`, :code:`int16`, :code:`uint32`, :code:`uint32`, :code:`uint64`, :code:`uint64`, :code:`bitN` with N the number of bits required.
  * - :code:`command_interface`
    - **Only for** :code:`rpdo`. Name of the command interface to be used inside :code:`ros2_control`.
  * - :code:`state_interface`
    - **Only for** :code:`tpdo`. Name of the state interface to be used inside :code:`ros2_control`.
  * - :code:`default`
    - **Only for** :code:`rpdo`. Default value to be sent if data received on the command interface is :code:`NaN`.
  * - :code:`mask`
    - Data mask, to be used with :code:`type` = :code:`bool`.
  * - :code:`factor`
    - Data conversion factor/scale (:code:`type` : :code:`double`).
  * - :code:`offset`
    - Data offset term (:code:`type` : :code:`double`).


.. warning:: For each channel, tags :code:`index`, :code:`sub_index` and :code:`type` are **mandatory** even if the channel is not used in order to fill the data layout expected by the module. All other tags can remain unset.
.. note:: Data type :code:`bitN` is used for gaps in the config. Refer to module manual if required.
.. note:: Data type :code:`bool` requires the use of the :code:`mask` option as the registers can only be read as a multiple of 8 bits.

.. note::

   Data (d) can be modified using the optional :code:`factor` (f) and :code:`offset` (o) parameters following a linear relation: :math:`d \longrightarrow f\times d + o`. Default value are :math:`f=1` and :math:`o=0`. It is particularly useful for:

  - scaling analog values to physical units,
  - take into account calibration offsets,
  - convert between different units,
  - take into account transmission parameters like gear reduction or screw lead for motor control.

Sync Manager Configuration
~~~~~~~~~~~~~~~~~~~~~~~~~~

同步管理器保护 DPRAM 区域不同时访问,从而确保数据的一致性。 `Synch Manager EtherCAT documentation <https://infosys.beckhoff.com/english.php?content=../content/1033/tc3_io_intro/4981170059.html&id=>`_.
同步管理器可以配置以下选项:

.. list-table::
  :widths: 15 35
  :header-rows: 1

  * - 同步管理器旗
    - 说明
  * - :code:`index`
    - 同步管理器索引。
  * - :code:`type`
    - 同步管理器类型。 可以是任意一种 :code:`output` 或 :code:`input`.
  * - :code:`pdo`
    - PDO  要映射到同步管理器上。可以 :code:`rpdo`, :code:`tpdo` 或 :code:`~`  如果空的话。
  * - :code:`watchdog`
    - 启用同步管理器监视器。 可以是 :code:`disable` 或 :code:`enable`.

.. note:: If :code:`sm`  未指定,默认同步管理器配置为:

  .. code-block:: yaml

    sm:  # Sync Manager
      - {index: 0, type: output, pdo: ~, watchdog: disable}
      - {index: 1, type: input, pdo: ~, watchdog: disable}
      - {index: 2, type: output, pdo: rpdo, watchdog: enable}
      - {index: 3, type: input, pdo: tpdo, watchdog: disable}

使用方法
-----

Beckhoff 的示例配置 EL3104 模拟输入模块 :

..  code-block:: yaml

  # Configuration file for Beckhoff EL3104
  vendor_id: 0x00000002
  product_id: 0x0c1e3052
  tpdo:  # TxPDO
    - index: 0x1a00
      channels:
        - {index: 0x3101, sub_index: 1, type: uint8}
        - {
            index: 0x3101,
            sub_index: 2,
            type: int16,
            state_interface: analog_input.1,
            factor: 0.000305185
          }
    - index: 0x1a01
      channels:
        - {index: 0x3102, sub_index: 1, type: uint8}
        - {
            index: 0x3102,
            sub_index: 2,
            type: int16,
            state_interface: analog_input.2,
            factor: 0.000305185
          }
  sm:  # Sync Manager
    - {index: 0, type: output, pdo: ~, watchdog: disable}
    - {index: 1, type: input, pdo: ~, watchdog: disable}
    - {index: 2, type: output, pdo: ~, watchdog: disable}
    - {index: 3, type: input, pdo: tpdo, watchdog: disable}

Beckhoff  EL2008  数字输出模块使用数据类型的示例配置 :code:`bool` 与 :code:`mask`:

.. code-block:: yaml

 # Configuration file for Beckhoff EL2008
  vendor_id: 0x00000002
  product_id: 0x07d83052
  rpdo:  # RxPDO
    - index: 0x1a00
      channels:
        - {index: 0x6000, sub_index: 1, type: bool, mask: 1, command_interface: d_output.1}
    - index: 0x1a01
      channels:
        - {index: 0x6010, sub_index: 1, type: bool}
    - index: 0x1a02
      channels:
        - {index: 0x6020, sub_index: 1, type: bool}
    - index: 0x1a03
      channels:
        - {index: 0x6030, sub_index: 1, type: bool, mask: 8, command_interface: d_output.4}
    - index: 0x1a04
      channels:
        - {index: 0x6040, sub_index: 1, type: bool}
    - index: 0x1a05
      channels:
        - {index: 0x6050, sub_index: 1, type: bool}
    - index: 0x1a06
      channels:
        - {index: 0x6060, sub_index: 1, type: bool}
    - index: 0x1a07
      channels:
        - {index: 0x6070, sub_index: 1, type: bool}
  sm:  # Sync Manager
    - {index: 0, type: output, pdo: rpdo, watchdog: enable}

.. note::  在此配置中, 仅使用数字输出 1 和 4, 并因此进行配置。 其他的频道都设置了强制标记。 :code:`index`, :code:`sub_index` 和 :code:`type` 以填充模块预期的数据布局。

此配置可用于控制 a :code:`gpio` 组件。这里是一个urdf 的示例 :code:`ros2_control` 使用此配置与 :code:`GenericEcSlave` plugin:

.. code-block:: xml

  <ros2_control name="ec_single_gpio" type="system">
      <hardware>
        <plugin>ethercat_driver/EthercatDriver</plugin>
        <param name="master_id">0</param>
        <param name="control_frequency">100</param>
      </hardware>

     <gpio name="gpio_0">
        <state_interface name="analog_input.1"/>
        <state_interface name="analog_input.2"/>
        <ec_module name="EL3104">
          <plugin>ethercat_generic_plugins/GenericEcSlave</plugin>
          <param name="alias">0</param>
          <param name="position">0</param>
          <param name="slave_config">/path/to/EL3104_slave_config.yaml</param>
        </ec_module>
      </gpio>

      <gpio name="gpio_1">
        <command_interface name="d_output.1"/>
        <command_interface name="d_output.4"/>
        <ec_module name="EL2008">
          <plugin>ethercat_generic_plugins/GenericEcSlave</plugin>
          <param name="alias">0</param>
          <param name="position">1</param>
          <param name="slave_config">/path/to/EL2008_slave_config.yaml</param>
        </ec_module>
      </gpio>
    </ros2_control>
