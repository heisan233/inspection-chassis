"""
语音播报订阅节点

功能：
1. 订阅 /voice_text
2. 接收 voice_client.py 已经格式化好的最终播报文本
3. 将播报内容放入队列
4. 后台线程依次调用 Edge TTS 播放
"""

import os
import queue
import subprocess
import threading
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

# ================================
# Edge TTS 配置
# ================================

VOICE = "zh-CN-XiaoxiaoNeural"

# 最多缓存多少条待播报消息
SPEECH_QUEUE_SIZE = 5


def play_speech(text: str, device: str) -> None:
    args = ["--voice", VOICE, "--text", text]
    if not device:
        subprocess.run(["edge-playback", *args], check=True, timeout=60)
        return

    # edge-playback 不转发 mpv 设备参数，指定设备时单独合成并播放。
    deadline = time.monotonic() + 60
    audio = subprocess.run(
        ["edge-tts", *args], stdout=subprocess.PIPE, check=True, timeout=60
    ).stdout
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise subprocess.TimeoutExpired("edge-tts", 60)
    subprocess.run(
        ["mpv", "--no-video", "--msg-level=all=error", f"--audio-device={device}", "-"],
        input=audio, check=True, timeout=remaining,
    )


class VoiceTTSNode(Node):
    def __init__(self):

        super().__init__("voice_tts_node")
        self.audio_device = os.getenv("AUDIO_DEVICE", "").strip()
        self.get_logger().info(f"语音输出设备：{self.audio_device or '自动选择'}")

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

        self.speech_queue = queue.Queue(maxsize=SPEECH_QUEUE_SIZE)

        # ================================
        # TTS后台线程
        # ================================

        self.tts_thread = threading.Thread(
            target=self.tts_worker,
            daemon=True,
        )

        self.tts_thread.start()

        self.get_logger().info("✅ 语音TTS节点已启动，等待 /voice_text 消息")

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
            self.get_logger().warning("收到空语音消息，跳过")
            return

        self.get_logger().info(f"收到语音播报内容：{speech_text}")

        # ================================
        # 将文本加入语音队列
        # ================================

        try:
            self.speech_queue.put_nowait(speech_text)

            self.get_logger().info(f"加入语音队列：{speech_text}")

        except queue.Full:
            # 队列满时：
            # 删除最旧的一条，优先保留最新巡检结果。

            self.get_logger().warning("语音队列已满，丢弃最旧消息")

            try:
                self.speech_queue.get_nowait()
                self.speech_queue.task_done()

            except queue.Empty:
                pass

            try:
                self.speech_queue.put_nowait(speech_text)

                self.get_logger().info(f"最新语音已加入队列：{speech_text}")

            except queue.Full:
                self.get_logger().error("语音队列仍然已满，本次播报丢弃")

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

            self.get_logger().info(f"🔊 开始语音播报：{speech_text}")

            try:
                play_speech(speech_text, self.audio_device)
                self.get_logger().info("✅ 语音播报完成")
            except subprocess.CalledProcessError as exc:
                self.get_logger().error(
                    f"{exc.cmd[0]} 执行失败，返回码 {exc.returncode}，"
                    f"输出设备：{self.audio_device or '自动选择'}"
                )
            except subprocess.TimeoutExpired:
                self.get_logger().error("语音播放超时")
            except FileNotFoundError as exc:
                self.get_logger().error(f"未找到语音命令：{exc.filename}")

            except Exception as exc:
                self.get_logger().error(f"TTS播放异常：{exc}")

            finally:
                self.speech_queue.task_done()


def main(args=None):

    rclpy.init(args=args)

    node = VoiceTTSNode()

    try:
        rclpy.spin(node)

    except KeyboardInterrupt:
        node.get_logger().info("收到退出指令，语音节点停止")

    finally:
        node.destroy_node()

        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
