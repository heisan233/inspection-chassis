可以打开EtherCAT的电动驱动器
===========================================

Canopen 还通过为类似设备建立标准的行为和通信对象来定义多个设备配置。在电动驱动器的情况下,配置由 **CiA402** ("驱动器和运动控制“的 CANopen 设备配置") 符合 `IEC <https://webstore.iec.ch/publication/23757>`_ CiA402规范在范围  OD  中指定特定对象 :code:`0x6000` to :code:`0x67fe`,什么保证,对于一个兼容CiA402的驱动器,典型的工艺值,如位置,速度,或扭矩定点和实际值,将始终在同一个地址相同的对象中定义,而无论制造商是谁,并通过这种简化不同驱动器的调试.  CIA402  也定义了一种与驱动器实际操作状态相对应的状态机器(9000000).:code:`Disabled`, :code:`Fault`, :code:`Switch ON` 这台国家机器由两台强制机器控制和监测。 PDO 条目 : :code:`Control Word` 和 :code:`Status Word`. 驱动器无法启动,直到状态机器进入适当的状态。

CANopen状态机器对设备的状态和驱动器的可能控制序列描述如下:

.. image:: https://webhelp.kollmorgen.com/kas/Content/Resources/Images/CoE%20status%20machine.png
  :width: 400
  :alt: ecm_lifecycle
  :align: center

可能的驱动状态如下:

.. list-table:: CiA 402 驱动器状态
  :widths: 15 35
  :header-rows: 1

  * - State
    - 说明
  * - :code:`NOT_READY_TO_SWITCH_ON`
    - 驱动器尚未准备好打开。 驱动器处于启动阶段。 驱动器运动功能已禁用。 没有建立通信。
  * - :code:`SWITCH_ON_DISABLED`
    - 无法通过 EtherCAT 接口启用驱动器。 驱动运动功能已禁用。
  * - :code:`READY_TO_SWITCH_ON`
    - 驱动器可以启用, 参数可以转移。 电源可以应用。 驱动器运动功能被禁用。
  * - :code:`SWITCHED_ON`
    - 驱动器被启用, 但闲置。 没有检测出错误。 电源被启用 Drive 运动功能被禁用。 参数可以被传输。 没有从 EtherCAT 接口中传输设置点。
  * - :code:`OPERATION_ENABLED`
    - 正常操作模式 没有检测到故障。 驱动运动函数和功率被启用。 电源被启用。 设置点是从 EtherCAT 接口中转移的。
  * - :code:`QUICK_STOP_ACTIVE`
    - 快速停止进程已执行。 驱动运动功能已禁用。 电源已启用。
  * - :code:`FAULT_REACTION_ACTIVE`
    - 发生了错误,错误反应过程被执行.
  * - :code:`FAULT`
    - 断层活动, Drive 停止,其功能被禁用。

国家过渡是内部事件或触发事件的结果。 :code:`Control Word`。当收到状态变化的命令触发器时,在任何其他命令处理之前进行转换。

可能的过渡状态、触发事件和采取的行动包括:

.. list-table:: CiA 402 驱动器状态转换
  :widths: 1 20 24
  :header-rows: 1

  * - 国家过渡
    - Event
    - Action
  * - :code:`0`
    - **自动过渡** 重置或重置应用程序后
    - 驱动设备自我测试 and/or  自我初始化必须进行
  * - :code:`1`
    - **自动过渡**
    - 通讯必须启动
  * - :code:`2`
    -  从控制设备或本地信号中关闭命令
    - None
  * - :code:`3`
    - 切换从控制设备或本地信号收到的命令
    - 高级电源必须转换 ON,如果可能的话
  * - :code:`4`
    - 启用从控制设备或本地信号收到的操作命令
    - 驱动器功能必须启用。 所有内部设置点已清除。
  * - :code:`5`
    - 禁用从控制设备或本地信号收到的操作命令
    - 驱动函数必须禁用。
  * - :code:`6`
    -  从控制设备或本地信号收到关闭命令
    - 高层电源如有可能必须切换 OFF .
  * - :code:`7`
    -  从控制设备或本地信号中快速停止或禁用电压命令
    - None
  * - :code:`8`
    -  从控制设备或本地信号中关闭命令
    - 驱动器功能必须禁用,如果可能,高级电源必须切换 OFF .
  * - :code:`9`
    - 禁用控制设备或本地信号的电压命令
    - 驱动器功能必须禁用,如果可能,高级电源必须切换 OFF .
  * - :code:`10`
    -  从控制设备或局部信号中禁用电压或快速停止命令
    - 高层电源如有可能必须切换 OFF .
  * - :code:`11`
    -  从控制设备或本地信号中快速停止命令
    - 快速停机功能必须启动.
  * - :code:`12`
    - 任何一种: - **自动过渡**  当快速停止功能完成,且快速停止选项代码为 1, 2, 3 或 4 时 - 禁用从控制设备收到的电压命令(取决于快速停止选项代码)
    - 驱动器功能必须禁用,如果可能,高级电源必须切换 OFF .
  * - :code:`13`
    - 错误信号
    - 配置的断层反应函数必须执行。
  * - :code:`14`
    - **自动过渡**
    - 驱动器功能必须禁用,如果可能,高级电源必须切换 OFF .
  * - :code:`15`
    - 故障从控制设备或本地信号重置命令.
    -  如果驱动器上目前不存在故障, 则要重设断层条件。 在离开断层状态后, 控制字中的断层重置位必须被控制设备清除。
  * - :code:`16`
    -  如果快速停止选项代码为 5, 6, 7, 或 8, 启用控制设备的操作命令
    -  必须启用驱动器函数

Canopen 使用 16 位数 :code:`Status Word` 和 :code:`Control Word` 用来监视和控制国家机器。 PDO 条目有以下位任务 :

.. list-table:: CiA 402 驱动器控制字和状态字
  :widths: 1 20 24
  :header-rows: 1

  * - Bit
    - :code:`Status Word` 名称
    - :code:`Control Word` 名称
  * - :code:`0`
    - 准备打开
    - 开关
  * - :code:`1`
    - 已打开
    - 禁用电压
  * - :code:`2`
    - 操作已启用
    - 快速停止
  * - :code:`3`
    - Fault
    - 启用操作
  * - :code:`4`
    - 电压已启用
    - 操作模式
  * - :code:`5`
    - 快速停止
    - 操作模式
  * - :code:`6`
    -  在已禁用时切换
    - 操作模式
  * - :code:`7`
    - 警告
    - 重置错误( 只对错误有效)
  * - :code:`8`
    - 特定制造商(保留)
    - Pause/halt
  * - :code:`9`
    - 远程( 总是 1)
    - Reserved
  * - :code:`10`
    - 达到的目标
    - Reserved
  * - :code:`11`
    - 内部限制活动
    - Reserved
  * - :code:`12`
    - 特定操作模式(保留)
    - Reserved
  * - :code:`13`
    - 特定操作模式(保留)
    - 特定制造商
  * - :code:`14`
    - 特定制造商(保留)
    - 特定制造商
  * - :code:`15`
    - 特定制造商(保留)
    - 特定制造商

.. image:: https://infosys.beckhoff.com/content/1033/ax2000-b110/Images/StateMachine04.gif
  :width: 700
  :alt: words

The :code:`Status Word` 仅由驱动器更新并写入 :code:`Safe-Op` 和 :code:`Operational` 状态。当前驱动器状态可以从该状态中的位数的逻辑组合中解码 :code:`Status Word`:

.. list-table:: CiA402 驱动状态表格 :code:`Status Word`
  :widths: 50 50
  :header-rows: 1

  * - :code:`Status Word`
    - State
  * - :code:`xxxx xxxx x0xx 0000`
    - 无法打开
  * - :code:`xxxx xxxx x1xx 0000`
    - 切换已禁用
  * - :code:`xxxx xxxx x01x 0001`
    - 准备打开
  * - :code:`xxxx xxxx x01x 0011`
    - 已打开
  * - :code:`xxxx xxxx x01x 0111`
    - 操作已启用
  * - :code:`xxxx xxxx x00x 0111`
    - 快速停止活动
  * - :code:`xxxx xxxx x0xx 1111`
    - 错误反应活动
  * - :code:`xxxx xxxx x0xx 1000`
    - Fault

控制命令允许通过设置控制词来操纵驱动器的状态。 命令是从位数的逻辑组合中建立起来的。 :code:`Control Word`:

.. list-table:: CIA402 驱动命令 :code:`Control Word`
  :widths: 25 25 25
  :header-rows: 1

  * - :code:`Control Word`
    - Command
    - 州过渡
  * - :code:`xxxx 0xxx x110`
    - Shutdown
    - 2, 6, 8
  * - :code:`xxxx 0xxx 0111`
    - 开关
    - 3
  * - :code:`xxxx 0xxx 1111`
    - 打开 + 启用操作
    - 3 + 4
  * - :code:`xxxx 0xxx xx0x`
    - Disable
    - 7, 9, 10, 12
  * - :code:`xxxx 0xxx x01x`
    - 快速停止
    - 7, 10, 11
  * - :code:`xxxx 0xxx 0111`
    - 禁用操作
    - 5
  * - :code:`xxxx 0xxx 1111`
    - 启用操作
    - 4, 16
  * - :code:`xxxx 1xxx xxxx`
    - 错误重置
    - 15
