#!/usr/bin/env python3

from urllib.parse import quote
from settings import camera, password

import cv2
import time
import threading
import logging
import os
import datetime
import io
import uuid
import numpy as np
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse, HTMLResponse
from contextlib import asynccontextmanager

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


CAMERA_IP = camera["ip"]
CAMERA_PORT = "554"
CAMERA_USER = quote(camera["user"], safe="")
CAMERA_PASS = quote(password, safe="")
RTSP_TRANSPORT = os.getenv("RTSP_TRANSPORT", "tcp")  # tcp 或 udp

class Camera:
    def __init__(self):
        """初始化摄像头"""
        self.camera_ip = CAMERA_IP
        self.camera_port = CAMERA_PORT
        self.username = CAMERA_USER
        self.password = CAMERA_PASS

        # 构建 RTSP URL，添加传输参数
        self.camera_url = f"rtsp://{self.username}:{self.password}@{self.camera_ip}:{self.camera_port}/stream"
        if RTSP_TRANSPORT.lower() == "tcp":
            self.camera_url += "?transport=tcp"
        elif RTSP_TRANSPORT.lower() == "udp":
            self.camera_url += "?transport=udp"

        # 摄像头状态
        self.cap = None
        self.is_camera_open = False
        self.frame = None
        self._stop_event = threading.Event()
        self.frame_lock = threading.Lock()
        self.frame_width = 640
        self.frame_height = 480

        # 启动摄像头线程
        self.camera_thread = threading.Thread(target=self.camera_loop)
        self.camera_thread.daemon = True
        self.camera_thread.start()

        logger.info("Camera initialized")

    def camera_loop(self):
        """摄像头读取循环，自动重连"""
        while not self._stop_event.is_set():
            try:
                if not self.is_camera_open:
                    logger.info(f"Connecting to camera: {self.camera_ip}")
                    self.cap = cv2.VideoCapture(
                        self.camera_url, cv2.CAP_FFMPEG,
                        [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000],
                    )

                    # 设置缓冲区大小（减小延迟）
                    self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 3)

                    if self.cap.isOpened():
                        self.is_camera_open = True
                        logger.info("Camera connected successfully")

                        # 获取实际分辨率
                        width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                        height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                        if width > 0 and height > 0:
                            self.frame_width, self.frame_height = width, height
                            logger.info(f"Camera resolution: {width}x{height}")
                        else:
                            logger.warning("Unable to get camera resolution, using default")
                    else:
                        logger.error("Failed to open camera")
                        time.sleep(2)
                        continue

                # 读取帧，添加错误处理和重试机制
                ret, frame = self.cap.read()
                if ret:
                    # 重置失败计数
                    self.frame_fail_count = 0
                    with self.frame_lock:
                        self.frame = frame.copy()
                else:
                    # 增加失败计数
                    if not hasattr(self, 'frame_fail_count'):
                        self.frame_fail_count = 0
                    self.frame_fail_count += 1

                    logger.warning(f"Failed to read frame from camera (attempt {self.frame_fail_count})")

                    # 只有连续多次失败才断开连接
                    if self.frame_fail_count >= 5:
                        logger.error("Too many frame read failures, reconnecting...")
                        self.is_camera_open = False
                        if self.cap:
                            self.cap.release()
                        time.sleep(2)
                    else:
                        # 短暂等待后继续尝试
                        time.sleep(0.1)

            except Exception as e:
                logger.error("Camera error: %s", type(e).__name__)
                self.is_camera_open = False
                if self.cap:
                    self.cap.release()
                time.sleep(2)

    def get_frame(self):
        """线程安全地获取当前帧（返回副本）"""
        with self.frame_lock:
            return self.frame.copy() if self.frame is not None else None

    def is_connected(self):
        """检查摄像头是否连接"""
        return self.is_camera_open

    def close(self):
        """关闭摄像头"""
        self._stop_event.set()
        self.camera_thread.join(timeout=8)
        if self.cap and not self.camera_thread.is_alive():
            self.cap.release()
        self.is_camera_open = False
        logger.info("Camera closed")

    def generate_frame(self):
        """生成视频流帧（供 StreamingResponse 使用）"""
        # 等待获取第一帧以确定分辨率
        timeout = 10
        start_time = time.time()
        while self.frame is None and (time.time() - start_time) < timeout and not self._stop_event.is_set():
            time.sleep(0.1)
        if self.frame is not None:
            h, w = self.frame.shape[:2]
            self.frame_height, self.frame_width = h, w
        else:
            w, h = self.frame_width, self.frame_height

        blank_frame = np.zeros((self.frame_height, self.frame_width, 3), dtype=np.uint8)
        frame_interval = 1 / 30.0  # 目标帧率
        last_time = time.time()
        frame_count = 0

        while not self._stop_event.is_set():
            frame = self.get_frame()
            if frame is None:
                # 无有效帧时返回空白图
                ret, buffer = cv2.imencode('.jpg', blank_frame)
                if ret:
                    yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' +
                           buffer.tobytes() + b'\r\n')
                time.sleep(0.033)
                continue

            try:
                ret, buffer = cv2.imencode('.jpg', frame)
                if ret:
                    frame_count += 1
                    if frame_count % 100 == 0:
                        logger.debug(f"Sent {frame_count} frames")
                    yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' +
                           buffer.tobytes() + b'\r\n')
                else:
                    logger.warning("Failed to encode frame, sending blank frame")
                    # 编码失败时返回空白帧
                    ret, buffer = cv2.imencode('.jpg', blank_frame)
                    if ret:
                        yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' +
                               buffer.tobytes() + b'\r\n')
            except Exception as e:
                logger.error(f"Error encoding frame: {str(e)}")
                # 编码错误时返回空白帧
                ret, buffer = cv2.imencode('.jpg', blank_frame)
                if ret:
                    yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' +
                           buffer.tobytes() + b'\r\n')

            # 控制帧率，避免 CPU 过高
            elapsed = time.time() - last_time
            if elapsed < frame_interval:
                time.sleep(frame_interval - elapsed)
            last_time = time.time()

    def take_photo(self, save_dir=None):
        """拍摄照片并保存到指定目录，返回 (文件路径, 是否成功)"""
        frame = self.get_frame()
        if frame is None:
            return None, False

        if save_dir is None:
            save_dir = os.path.join(os.getcwd(), "photos")
        os.makedirs(save_dir, exist_ok=True)

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        unique_id = uuid.uuid4().hex[:8]
        filename = os.path.join(save_dir, f"photo_{timestamp}_{unique_id}.jpg")

        try:
            ret = cv2.imwrite(filename, frame)
            if ret:
                logger.info(f"Photo saved: {filename}")
                return filename, True
            else:
                logger.error(f"Failed to save photo: {filename}")
                return filename, False
        except Exception as e:
            logger.error(f"Error saving photo: {e}")
            return None, False


# 使用 lifespan 管理应用生命周期
@asynccontextmanager
async def lifespan(app: FastAPI):
    global camera_instance
    camera_instance = Camera()
    yield
    if camera_instance:
        camera_instance.close()
    logger.info("Camera web server shutdown")

app = FastAPI(title="Camera Web Interface", lifespan=lifespan)
camera_instance = None


@app.get("/video_feed")
async def video_feed():
    """视频流端点"""
    if camera_instance:
        return StreamingResponse(camera_instance.generate_frame(),
                                 media_type="multipart/x-mixed-replace; boundary=frame")
    else:
        return {"error": "Camera not initialized"}


@app.post("/take_photo")
async def take_photo(request: Request):
    """拍照端点"""
    if not camera_instance or not camera_instance.is_connected():
        return {"success": False, "message": "Camera not connected"}

    temp_dir = os.path.join(os.getcwd(), "temp_photos")
    filename, success = camera_instance.take_photo(temp_dir)

    if success and filename:
        return {
            "success": True,
            "message": "Photo taken successfully",
            "filename": os.path.basename(filename),
            "download_url": f"/download_photo?filename={os.path.basename(filename)}"
        }
    else:
        return {"success": False, "message": "Failed to take photo"}


@app.get("/download_photo")
async def download_photo(filename: str):
    """照片下载端点"""
    temp_dir = os.path.join(os.getcwd(), "temp_photos")
    file_path = os.path.join(temp_dir, filename)

    if (os.path.basename(filename) != filename or not filename.startswith("photo_")
            or not filename.endswith(".jpg") or os.path.islink(file_path)
            or not os.path.isfile(file_path)):
        return {"error": "Photo not found"}

    try:
        with open(file_path, "rb") as f:
            file_content = f.read()
        return StreamingResponse(
            io.BytesIO(file_content),
            media_type="image/jpeg",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        logger.error(f"Error downloading photo: {e}")
        return {"error": "Failed to download photo"}


@app.get("/", response_class=HTMLResponse)
async def index():
    """主页面"""
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Camera Web Interface</title>
        <style>
            body {
                font-family: Arial, sans-serif;
                text-align: center;
                margin: 0;
                padding: 20px;
                background-color: #f0f0f0;
            }
            .container {
                max-width: 800px;
                margin: 0 auto;
                background-color: white;
                border-radius: 10px;
                box-shadow: 0 0 10px rgba(0,0,0,0.1);
                padding: 20px;
            }
            h1 {
                color: #333;
            }
            .video-container {
                margin: 20px 0;
            }
            .photo-button {
                background-color: #4CAF50;
                color: white;
                border: none;
                padding: 15px 32px;
                text-align: center;
                text-decoration: none;
                display: inline-block;
                font-size: 16px;
                margin: 10px 2px;
                cursor: pointer;
                border-radius: 5px;
                transition: background-color 0.3s;
            }
            .photo-button:hover {
                background-color: #45a049;
            }
            .status {
                margin-top: 20px;
                padding: 10px;
                border-radius: 5px;
                font-weight: bold;
            }
            .success {
                background-color: #d4edda;
                color: #155724;
            }
            .error {
                background-color: #f8d7da;
                color: #721c24;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>摄像头监控界面</h1>
            <div class="video-container">
                <h2>实时视频流</h2>
                <img src="/video_feed" width="100%" />
            </div>
            <button class="photo-button" onclick="takePhoto()">拍摄照片</button>
            <div id="status" class="status"></div>
        </div>

        <script>
            function takePhoto() {
                document.getElementById('status').innerHTML = '正在拍摄...';
                fetch('/take_photo', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    }
                })
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        const downloadUrl = data.download_url;
                        document.getElementById('status').innerHTML =
                            '<div class="success">' +
                            '<p>照片拍摄成功！</p>' +
                            '<p>文件名: ' + data.filename + '</p>' +
                            '<p><a href="' + downloadUrl + '" target="_blank" class="download-link">点击下载照片</a></p>' +
                            '<p>或右键点击链接选择"另存为"保存到您的电脑</p>' +
                            '</div>';
                        setTimeout(() => {
                            const link = document.createElement('a');
                            link.href = downloadUrl;
                            link.download = data.filename;
                            document.body.appendChild(link);
                            link.click();
                            document.body.removeChild(link);
                        }, 1000);
                    } else {
                        document.getElementById('status').innerHTML =
                            '<div class="error">拍照失败: ' + data.message + '</div>';
                    }
                })
                .catch(error => {
                    document.getElementById('status').innerHTML =
                        '<div class="error">请求失败: ' + error.message + '</div>';
                });
            }
        </script>
    </body>
    </html>
    """
    return html_content


def main():
    """启动 Web 服务器"""
    print("启动摄像头 Web 服务器...")

    print("按 Ctrl+C 停止服务器")
    uvicorn.run(app, host=os.environ["TOOLS_BIND"], port=8000, reload=False)


if __name__ == '__main__':
    main()
