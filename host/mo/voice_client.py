#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
语音播报消息发布模块

职责：
1. 接收 wechat_client 已经完成筛选和范围判断的 checked_data；
2. 将结果格式化成适合语音播报的文本；
3. 通过 ROS2 std_msgs/msg/String 发布到 /voice_text 话题。

本模块：
- 不负责 TTS 和音频播放；
- 只负责“格式化 + ROS2 发布”。

示例：
    2号仪表，当前读数28.5，状态正常。
"""

from __future__ import annotations

from typing import Any

from std_msgs.msg import String


VOICE_TOPIC = "/voice_text"

_voice_publisher = None
_voice_publisher_node = None


def format_value(value: Any) -> str:
    """将识别值转换成简洁的播报字符串。"""
    if value is None:
        return ""

    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)

    if isinstance(value, int):
        return str(value)

    return str(value).strip()


def format_voice_result(checked_data: list[dict]) -> str:
    """
    将 wechat_client 返回的 checked_data 格式化为播报内容。

    输入示例：
        [
            {
                "position": "1-1-1",
                "name": "2号仪表",
                "value": 28.5,
                "min": 15.0,
                "max": 35.0,
                "status": "正常"
            }
        ]

    输出：
        2号仪表，当前读数28.5，状态正常。
    """
    if not checked_data:
        return ""

    messages = []

    for item in checked_data:
        if not isinstance(item, dict):
            continue

        name = str(
            item.get(
                "name",
                item.get("position", "仪表"),
            )
        )

        value_str = format_value(item.get("value"))
        status = str(item.get("status", "未知"))

        if value_str:
            message = (
                f"{name}，"
                f"当前读数{value_str}，"
                f"状态{status}"
            )
        else:
            message = (
                f"{name}，"
                f"当前未识别到有效读数，"
                f"状态{status}"
            )

        messages.append(message)

    if not messages:
        return ""

    return "。".join(messages) + "。"


def init_voice_publisher(node):
    """
    使用 motion_homing720.py 已有的 ROS2 Node 提前创建语音发布器。

    提前创建 Publisher 可以给 ROS2 DDS 留出发现订阅端的时间，
    降低首次语音消息刚创建 Publisher 就立即发布而丢失的概率。
    """
    global _voice_publisher
    global _voice_publisher_node

    if (
        _voice_publisher is None
        or _voice_publisher_node is not node
    ):
        _voice_publisher = node.create_publisher(
            String,
            VOICE_TOPIC,
            10,
        )
        _voice_publisher_node = node

        node.get_logger().info(
            f"✅ 语音发布器创建成功 | topic={VOICE_TOPIC}"
        )

    return _voice_publisher


def notify_voice(
    node,
    checked_data: list[dict],
) -> bool:
    """
    格式化并发布语音播报消息。

    参数：
        node:
            motion_homing720.py 中现有的 ROS2 Node。

        checked_data:
            wechat_client.notify_wechat() 返回的、
            已经完成筛选和状态判断的数据。

    返回：
        True  - 已发布语音文本
        False - 无可发布内容
    """
    if not checked_data:
        node.get_logger().warn(
            "语音播报数据为空，跳过发布"
        )
        return False

    voice_text = format_voice_result(
        checked_data
    )

    if not voice_text:
        node.get_logger().warn(
            "语音播报内容为空，跳过发布"
        )
        return False

    publisher = init_voice_publisher(node)

    msg = String()
    msg.data = voice_text

    publisher.publish(msg)

    node.get_logger().info(
        f"🔊 发布语音播报：{voice_text}"
    )

    return True
