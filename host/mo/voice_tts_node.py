#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
语音播报订阅节点

功能：
1. 订阅 /voice_text
2. 接收 voice_client.py 已经格式化好的最终播报文本
3. 将播报内容放入队列
4. 后台线程依次调用 Edge TTS 播放
"""

import queue
import threading
import subprocess

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


# ================================
# Edge TTS 配置
# ================================

VOICE = "zh-CN-XiaoxiaoNeural"

# 最多缓存多少条待播报消息
SPEECH_QUEUE_SIZE = 5


class VoiceTTSNode(Node):

    def __init__(self):

        super().__init__("voice_tts_node")

        # ================================
        # ROS2订阅
        # ================================

        self.subscription = self.create_subscription(
            String,
            "/voice_text",
            self.voice_callback,
            10,
        )

        # ================================
        # 语音队列
        # ================================

        self.speech_queue = queue.Queue(
            maxsize=SPEECH_QUEUE_SIZE
        )

        # ================================
        # TTS后台线程
        # ================================

        self.tts_thread = threading.Thread(
            target=self.tts_worker,
            daemon=True,
        )

        self.tts_thread.start()

        self.get_logger().info(
            "✅ 语音TTS节点已启动，等待 /voice_text 消息"
        )

    # ==================================================
    # ROS2回调
    # ==================================================

    def voice_callback(self, msg: String):
        """
        接收 voice_client.py 发布的最终语音文本。

        示例：

        2号仪表，当前读数28.5，状态正常。
        """

        speech_text = msg.data.strip()

        if not speech_text:
            self.get_logger().warning(
                "收到空语音消息，跳过"
            )
            return

        self.get_logger().info(
            f"收到语音播报内容：{speech_text}"
        )

        # ================================
        # 将文本加入语音队列
        # ================================

        try:

            self.speech_queue.put_nowait(
                speech_text
            )

            self.get_logger().info(
                f"加入语音队列：{speech_text}"
            )

        except queue.Full:

            # 队列满时：
            # 删除最旧的一条，优先保留最新巡检结果。

            self.get_logger().warning(
                "语音队列已满，丢弃最旧消息"
            )

            try:

                self.speech_queue.get_nowait()
                self.speech_queue.task_done()

            except queue.Empty:
                pass

            try:

                self.speech_queue.put_nowait(
                    speech_text
                )

                self.get_logger().info(
                    f"最新语音已加入队列：{speech_text}"
                )

            except queue.Full:

                self.get_logger().error(
                    "语音队列仍然已满，本次播报丢弃"
                )

    # ==================================================
    # TTS后台线程
    # ==================================================

    def tts_worker(self):
        """
        后台语音播放线程。

        speech_queue.get() 会等待消息，
        但只阻塞TTS线程，
        不影响ROS2主线程。
        """

        while True:

            speech_text = self.speech_queue.get()

            self.get_logger().info(
                f"🔊 开始语音播报：{speech_text}"
            )

            try:

                result = subprocess.run(
                    [
                        "edge-playback",
                        "--voice",
                        VOICE,
                        "--text",
                        speech_text,
                    ],
                    check=False,
                )

                if result.returncode == 0:

                    self.get_logger().info(
                        "✅ 语音播报完成"
                    )

                else:

                    self.get_logger().error(
                        "edge-playback执行失败，"
                        f"返回码：{result.returncode}"
                    )

            except FileNotFoundError:

                self.get_logger().error(
                    "未找到 edge-playback，"
                    "请确认 edge-tts 已正确安装"
                )

            except Exception as exc:

                self.get_logger().error(
                    f"TTS播放异常：{exc}"
                )

            finally:

                self.speech_queue.task_done()


def main(args=None):

    rclpy.init(args=args)

    node = VoiceTTSNode()

    try:

        rclpy.spin(node)

    except KeyboardInterrupt:

        node.get_logger().info(
            "收到退出指令，语音节点停止"
        )

    finally:

        node.destroy_node()

        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()