# VDA 5050 2.1.0 简体中文导读

VDA 5050 定义厂内物流场景下中央调度系统与自动导引车（AGV）之间的通信接口。调度系统分配订单、规划路线和管理交通。车辆负责定位、沿路线行驶、执行动作和报告状态。实现所需的字段约束、状态转换和时序见[英文规范](VDA5050_EN.md)。原作者和许可见 [LICENSE.txt](LICENSE.txt)。

## 第 1 至 5 章：范围和通信流程

| 原文章节 | 内容 |
| --- | --- |
| [第 1、2 章](VDA5050_EN.md#1-foreword) | 说明标准的背景和目标，以及把不同厂商、不同自主程度的车辆接入同一调度系统的需求。 |
| [第 3 章](VDA5050_EN.md#3-scope) | 界定调度系统与车辆之间的消息接口。路线网络和现场设备需要在集成时配置。 |
| [第 4 章](VDA5050_EN.md#4-requirements-and-protocol-definition) | 消息使用 MQTT 传输，负载使用 JSON，最低兼容版本为 MQTT 3.1.1。 |
| [第 5 章](VDA5050_EN.md#5-process-and-content-of-communication) | 运营方提供路线网络和车辆配置，调度系统经 MQTT 代理发出订单，车辆执行订单并回报状态。集成时要匹配调度与车端的地图坐标系。 |

## 第 6 章：协议

[字段约定](VDA5050_EN.md#61-symbols-of-the-tables-and-meaning-of-formatting)涵盖可选字段、字符范围、长度和 JSON 类型。[协议头](VDA5050_EN.md#64-protocol-header)包括 `headerId`、`timestamp`、`version`、`manufacturer` 和 `serialNumber`，这些字段位于消息的顶层。

[本地 MQTT 代理的主题层级](VDA5050_EN.md#63-mqtt-topic-levels)建议使用 `interfaceName/majorVersion/manufacturer/serialNumber/topic`，例如 `uagv/v2/KIT/0001/order`。连接主题使用 QoS 1，其余五种主题使用 QoS 0。连接安全和遗嘱消息见 [MQTT 连接与服务质量](VDA5050_EN.md#62-mqtt-connection-handling-security-and-qos)。

| 主题 | 发布方 | 用途 |
| --- | --- | --- |
| `order` | 调度系统 | 下发车辆行驶订单和订单更新。 |
| `instantActions` | 调度系统 | 下发需要立即处理的动作。 |
| `state` | 车辆 | 上报车辆和订单的执行状态。 |
| `visualization` | 车辆 | 为可视化提供较高频的位置数据。此主题可选。 |
| `connection` | 代理或车辆 | 报告 MQTT 连接状态。 |
| `factsheet` | 车辆 | 报告车辆能力和参数，帮助调度系统配置车辆。 |

- [订单与取消](VDA5050_EN.md#66-topic-order-from-master-control-to-agv)说明节点、边、订单更新、拒绝和取消。车辆按已释放的节点和边执行。代理断开时，车辆保存订单并执行至最后一个已释放节点。
- [地图](VDA5050_EN.md#67-maps)涵盖地图的分发、状态报告、下载、启用和删除。
- [动作](VDA5050_EN.md#68-actions)描述预定义动作的参数和适用范围。[即时动作](VDA5050_EN.md#69-topic-instantactions-from-master-control-to-agv)单独使用 MQTT 主题传输。
- [状态](VDA5050_EN.md#610-topic-state-from-agv-to-master-control)涵盖车辆经过节点和边时的状态更新、后续路线请求、信息和错误。[动作状态](VDA5050_EN.md#611-action-states)及[阻塞方式](VDA5050_EN.md#612-action-blocking-types-and-sequence)规定动作进度和执行顺序。
- [可视化](VDA5050_EN.md#613-topic-visualization)、[连接](VDA5050_EN.md#614-topic-connection)和[车辆能力](VDA5050_EN.md#615-topic-factsheet)分别规定附加位置数据、MQTT 连接报告，以及物理参数、协议能力、几何和载荷配置。

## 第 7 至 8 章：实现参考

[最佳实践](VDA5050_EN.md#7-best-practice)给出错误引用和参数格式示例。[术语表](VDA5050_EN.md#8-glossary)用于核对订单、路线和车辆术语。
