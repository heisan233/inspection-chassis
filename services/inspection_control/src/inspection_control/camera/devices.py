import os
import time
import xml.etree.ElementTree as ET
from contextlib import ExitStack

import requests
import serial
from requests.auth import HTTPDigestAuth

from common.protocols import ServiceError


class Camera:
    def __init__(self, config):
        camera = config["camera"]
        self.channel = camera["channel"]
        self.url = f"http://{camera['ip']}/ISAPI"
        self.resources = ExitStack()
        self.session = self.resources.enter_context(requests.Session())
        self.session.trust_env = False
        self.session.auth = HTTPDigestAuth(camera["user"], os.environ["CAMERA_PASSWORD"])
        ptz = config["ptz"]
        self.address = ptz["address"]
        self.port = self.resources.enter_context(
            serial.Serial(
                os.getenv("PTZ_PORT", "/dev/ttyTHS1"),
                ptz["baudrate"],
                timeout=0.5,
                write_timeout=1,
                exclusive=True,
            )
        )
        self.presets = {}

    def close(self):
        self.resources.close()

    def _api(self, path, body=None):
        response = self.session.request(
            "GET" if body is None else "PUT",
            self.url + path,
            data=body,
            timeout=5,
            headers={"Content-Type": "application/xml"},
        )
        response.raise_for_status()
        return response.content

    def check(self):
        if not self.port.is_open:
            raise ServiceError("ptz", "云台串口未连接")
        raw = self._api(f"/PTZCtrl/channels/{self.channel}/presets")
        self.presets.clear()
        for item in ET.fromstring(raw).findall(".//{*}PTZPreset"):
            name, number = item.findtext("./{*}presetName"), item.findtext("./{*}id")
            if name and number and number.isdigit():
                self.presets.setdefault(name, number)
        if not self.presets:
            raise ServiceError("camera", "未读取到相机预置点")

    def _command(self, command, expected=None):
        body = bytes([self.address, 0, command, 0, 0])
        self.port.reset_input_buffer()
        self.port.write(b"\xff" + body + bytes([sum(body) & 255]))
        if expected is not None:
            frame = self.port.read(7)
            if not frame:
                raise ServiceError("ptz_timeout", f"云台指令 {command:#04x} 未收到应答")
            if len(frame) != 7 or frame[:2] != bytes([255, self.address]):
                raise ServiceError("ptz", f"云台指令 {command:#04x} 响应长度或地址错误，收到 {len(frame)} 字节")
            if frame[3] != expected or sum(frame[1:6]) & 255 != frame[6]:
                raise ServiceError("ptz_frame", f"云台指令 {command:#04x} 响应异常：{frame.hex()}")
            return int.from_bytes(frame[4:6], "big") / 100

    def self_test(self):
        self._command(0x0F)
        time.sleep(30)
        # 部分云台复位超过 30 秒，只重问角度和倍率。绝不重复发送复位指令。
        deadline = time.monotonic() + 35
        values = []
        for command in (0x51, 0x53, 0x55):
            if values:
                time.sleep(0.3)
            for attempt in range(36):
                try:
                    values.append(self._command(command, command + 8))
                    break
                except ServiceError as exc:
                    if (exc.kind not in ("ptz_timeout", "ptz_frame") or attempt == 35
                            or time.monotonic() >= deadline):
                        raise
                    time.sleep(1)
        return values

    def capture(self, name, options):
        if name not in self.presets:
            self.check()
        if name not in self.presets:
            raise ServiceError("preset", f"无此预置点: {name}")
        channel = self.channel
        image = f"/Image/channels/{channel}"
        if options and options.focus:
            focus = options.focus
            self._api(
                image + "/focusConfiguration",
                f"<FocusConfiguration><focusStyle>{focus.style}</focusStyle>"
                f"<focusLimited>{focus.limited}</focusLimited></FocusConfiguration>",
            )
            time.sleep(0.5)
        if options and options.color:
            color = options.color
            self._api(
                image + "/color",
                '<Color version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
                f"<brightnessLevel>{color.brightness}</brightnessLevel>"
                f"<contrastLevel>{color.contrast}</contrastLevel>"
                f"<saturationLevel>{color.saturation}</saturationLevel></Color>",
            )
            time.sleep(0.5)
        ptz = f"/PTZCtrl/channels/{channel}"
        self._api(f"{ptz}/presets/{self.presets[name]}/goto", "")
        time.sleep(2)
        for _ in range(10):
            status = ET.fromstring(self._api(ptz + "/status"))
            if status.findtext(".//{*}isMoving", "false").lower() != "true":
                break
            time.sleep(0.5)
        else:
            raise ServiceError("ptz", "云台未稳定")
        time.sleep(2)
        self._api(
            f"/System/Video/inputs/channels/{channel}/focus",
            '<FocusData version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            "<focus>60</focus></FocusData>",
        )
        time.sleep(5)
        for attempt in range(2):
            try:
                photo = self._api(f"/Streaming/channels/{channel}01/picture")
                if photo:
                    return photo
            except requests.RequestException:
                if attempt:
                    raise
        raise ServiceError("camera", "抓图为空")
