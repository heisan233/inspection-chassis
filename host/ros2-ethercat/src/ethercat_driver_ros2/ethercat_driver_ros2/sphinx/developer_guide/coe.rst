打开EtherCAT
=====================

CANopen over EtherCAT(CoE)协议允许安装CANopen的设备在基于EtherCAT的工业以太网网络上使用.

CANopen
-------

CANopen是一份基于以下内容的通信协议: `CAN (Controller Area Network) <https://www.ni.com/en-us/innovations/white-papers/06/controller-area-network--can--overview.html>`_ 物理通信标准。 `OSI communication model <https://www.motioncontroltips.com/what-is-industrial-ethernet-and-how-does-it-differ-from-standard-ethernet/>`_, CAN 指定物理和数据链接层,而Canopen则处理更高层——网络、运输、会话、演示文稿和应用。

Canopen协议定义了自动化设备的配置和访问方式,以及信件的交换方式. Canopen是基于对象的,意思是网络中的每个节点(驱动器,控制器,编码器, I/O ,以及其他设备)都有一个包含通信对象的对象词典( OD ),其中包含通信对象. 这些通信对象覆盖网络管理数据;特殊功能;循环配置数据,由 服务数据对象 (SDOs)处理;循环实时数据,由 过程数据对象 (PDOs)处理:

- **过程数据对象 ( PDO )** 包含 OD  作为进程变量周期性转移的条目。在配置阶段开始循环通信之前,特别 OD 对象被映射到此结构。 PDO 条目在交换的数据集中有一个定义的偏移,封装在以太网框中,这样,在循环阶段,从站的硬件可以找到相关的数据。在循环通信开始后, PDO 条目在每个周期中由主站与从站交换,如果不重新配置网络的通信配置,就无法更改。
-  **服务数据对象 ( SDO )** 包含可以周期性地交换对象字典条目。 SDO 作为邮箱发送和缓冲收到的数据。此通信是循环的,依赖于通信周期中可用的带宽。此通信不是决定性的,最适合传输配置数据。

对象词典的使用, 服务数据对象 ,和 过程数据对象 是Canopen协议的关键组成部分,SDOs是对象词典的读写访问机制.

OD 对象的每个条目都得到索引地址,有时还得到一个子索引子地址,每个 OD 对象由16位和数据索引组成。在此背景中,地址介于 :code:`0x1000` 和 :code:`0x1fff` 包含通信对象,介于 :code:`0x2000` 和 :code:`0x5999` 制造商特定对象和从 :code:`0x6000` 设备配置对象。

由于其硬件成本低、设备和应用程序配置范围广、执行简单,所以Canopen被广泛使用。 它也非常可靠,提供了实时通信,使其适合工业应用。

EtherCAT
--------

以太网是一个工业以太网网络。 以太网基于标准以太网硬件,但采用“飞上处理”的方法来传输和传递消息。以太网除了是实时联网协议外,还具有决定性意义,即它保证消息在指定、可预测的时间段内被传送(或事件将发生),而不是速度更慢或更快。以太网允许节点(devices)之间高达100米,并且可以提供高达100 Mbps的数据传输速率,周期时间小于100微秒,而且由于分布的同步时钟,速度极低。

Can 打开EtherCAT( CoE) 协议
------------------------------------

Canopen on EtherCAT(CoE)允许Canopen通信协议通过一个EtherCAT网络执行,提供方便用户,成本效益高的解决方案,提供决定性的数据传送,同时在较长的网络长度上提供更快的传输速度.

CANopen在EtherCAT上的使用是可能的,这在很大程度上是因为EtherCAT执行同样的通信系统,包括对象词典,SDOs(the etherCAT). SDO 协议直接从Canopen执行,不作任何修改)和PDOs。 PDO 帧是决定性的,没有Canopen规定的8字节限制. Canopen over EtherCAT 也支持Canopen 设备配置文件,其中具体规定了设备的参数和行为,以及设备类特定状态机器.

.. image:: https://b2600047.smushcdn.com/2600047/wp-content/uploads/2021/12/Applied-Motion-CANopen-over-EtherCAT.png
  :width: 400
  :alt: coe
  :align: center
