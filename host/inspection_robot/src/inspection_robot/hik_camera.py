import time
import requests
import xml.etree.ElementTree as ET
from collections import defaultdict
from requests.auth import HTTPDigestAuth

from inspection_robot.app_logger import logger
from inspection_robot.config import HIK_CONFIG
from inspection_robot.interface import SnapshotResult


class HikCamera:
    VALID_FOCUS_STYLES = {"MANUAL", "SEMIAUTOMATIC", "AUTO"}

    def __init__(self, ip, user, pwd):
        self.ip = ip
        self.session = requests.Session()
        self.session.auth = HTTPDigestAuth(user, pwd)
        self.session.trust_env = False

    def close(self):
        self.session.close()

    def get_device_info(self):
        """获取并打印设备基本信息"""
        url = f"{HIK_CONFIG.BASE_URL}/System/deviceInfo"
        try:
            response = self.session.get(url, timeout=5)
            if response.status_code == 200:
                # 解析 XML
                root = ET.fromstring(response.content)

                # 提取常用字段 (注意：ISAPI 的 XML 通常带有命名空间)
                # 为简化处理，这里使用通配符获取标签内容
                info = {
                    "deviceName": root.findtext(".//{*}deviceName"),
                    "model": root.findtext(".//{*}model"),
                    "serialNumber": root.findtext(".//{*}serialNumber"),
                    "firmwareVersion": root.findtext(".//{*}firmwareVersion"),
                    "macAddress": root.findtext(".//{*}macAddress"),
                }

                logger.info("--- 设备信息汇总 ---")
                for key, value in info.items():
                    logger.info(f"{key}: {value}")
                return info
            elif response.status_code == 401:
                logger.error("认证失败：用户名或密码错误")
            else:
                logger.error(f"获取失败，状态码: {response.status_code}")
        except Exception as e:
            logger.exception(f"网络连接异常: {e}")
            return None

    def is_isapi_available(self, timeout=5):
        """检查相机 ISAPI 是否可访问"""
        url = f"{HIK_CONFIG.BASE_URL}/System/deviceInfo"
        try:
            response = self.session.get(url, timeout=timeout)
            if response.status_code == 200:
                logger.info("相机API已可用")
                return True

            logger.warning(f"相机API暂不可用，状态码: {response.status_code}")
            return False
        except Exception as e:
            logger.warning(f"相机API检查失败: {e}")
            return False

    def wait_until_isapi_available(self, timeout=30, interval=1, request_timeout=5):
        """轮询等待相机 ISAPI 可用，超时返回 False"""
        deadline = time.monotonic() + timeout
        while True:
            if self.is_isapi_available(timeout=request_timeout):
                return True

            if time.monotonic() >= deadline:
                logger.error(f"等待相机API可用超时，超时时间: {timeout} 秒")
                return False

            time.sleep(interval)

    def get_ptz_status(self, channel=1):
        """获取当前云台坐标和状态"""
        url = f"{HIK_CONFIG.BASE_URL}/PTZCtrl/channels/{channel}/status"
        try:
            response = self.session.get(url, timeout=5)
            if response.status_code == 200:
                root = ET.fromstring(response.content)

                # 提取坐标数据 (使用通配符忽略命名空间)
                status = {
                    "p": root.findtext(".//{*}azimuth"),  # 水平
                    "t": root.findtext(".//{*}elevation"),  # 垂直
                    "z": root.findtext(".//{*}absoluteZoom"),  # 变倍
                    "moving": root.findtext(".//{*}isMoving") == "true",
                }

                logger.info(
                    f"当前位置: 水平P={status['p']}, 垂直T={status['t']}, 变倍Z={status['z']} (正在移动: {status['moving']})"
                )
                return status
        except Exception as e:
            logger.error(f"云台状态获取失败: {e}")
        return None

    def get_preset_list(self, channel=1):
        """获取所有已设置的预置点列表"""
        url = f"{HIK_CONFIG.BASE_URL}/PTZCtrl/channels/{channel}/presets"
        try:
            response = self.session.get(url, timeout=5)
            if response.status_code == 200:
                # 解析返回的 XML
                root = ET.fromstring(response.content)

                # 查找所有的预置点节点
                # 使用 {*} 通配符忽略命名空间
                presets = []
                for item in root.findall(".//{*}PTZPreset"):
                    preset_id = item.findtext(".//{*}id")
                    preset_name = item.findtext(".//{*}presetName")

                    presets.append({"id": preset_id, "name": preset_name})

                logger.info(f"--- 预置点列表 (共 {len(presets)} 个) ---")
                for p in presets:
                    logger.info(f"ID: {p['id']}, 名称: {p['name']}")

                return presets
            else:
                logger.error(f"无法获取列表，状态码: {response.status_code}")
        except Exception as e:
            logger.exception(f"预置点获取失败: {e}")
        return []

    def build_inspection_point_dict(self, presets):
        """根据预置点名称构建巡检点位到预置点 ID 列表的映射"""
        inspection_point_dict = defaultdict(list)

        for preset in presets:
            preset_id = preset.get("id")
            preset_name = preset.get("name")

            if not preset_id or not preset_name or "-" not in preset_name:
                continue

            inspection_point, photo_point = preset_name.split("-", 1)
            if (
                not inspection_point
                or not photo_point
                or not inspection_point.isdigit()
                or not photo_point.isdigit()
            ):
                continue

            inspection_point_dict[inspection_point].append(preset_id)

        return dict(inspection_point_dict)

    def build_preset_name_dict(self, presets):
        """根据预置点名称构建名称到 ID 的映射，重复名称保留首次出现"""
        preset_name_dict = {}

        for preset in presets:
            preset_id = preset.get("id")
            preset_name = preset.get("name")

            if not preset_id or not preset_name:
                continue

            if preset_name in preset_name_dict:
                continue

            preset_name_dict[preset_name] = preset_id

        return preset_name_dict

    def get_snapshot(self, channel=1, stream_type=1):
        """获取当前画面单帧图片，成功时返回图片字节数据"""
        stream_id = f"{channel}{stream_type:02d}"
        url = f"{HIK_CONFIG.BASE_URL}/Streaming/channels/{stream_id}/picture"
        try:
            response = self.session.get(url, timeout=5)
            if response.status_code == 200:
                logger.info(f"抓图成功，通道 {channel}，码流 {stream_type}")
                return SnapshotResult(
                    content=response.content,
                    content_type=response.headers.get("Content-Type"),
                )

            logger.error(f"抓图失败，状态码: {response.status_code}")
        except Exception as e:
            logger.exception(f"抓图请求失败: {e}")
        return None

    def test_api(self, url):
        """测试指定 URL，返回响应状态码和 XML 响应体"""
        url = f"{HIK_CONFIG.BASE_URL}{url}"
        try:
            response = self.session.get(url, timeout=5)
            return {
                "status_code": response.status_code,
                "xml": response.text,
            }
        except Exception as e:
            logger.exception(f"API 测试请求出错: {e}")
            return None

    def goto_preset_with_check(self, channel, preset_id):
        url = (
            f"{HIK_CONFIG.BASE_URL}/PTZCtrl/channels/{channel}/presets/{preset_id}/goto"
        )

        # 1. 发送切换指令
        try:
            response = self.session.put(url, timeout=5)
            if response.status_code != 200:
                logger.error(f"指令拒绝: {response.status_code}")
                return False

            logger.success(f"指令已送达，云台正在转向预置点{preset_id}...")

            # 2. 物理延迟（根据云台转速调整）
            time.sleep(2)

            # 3. (可选) 获取当前状态进行核对
            status_url = f"{HIK_CONFIG.BASE_URL}/PTZCtrl/channels/{channel}/status"
            status_resp = self.session.get(status_url)
            if status_resp.status_code == 200:
                # 这里可以解析 XML 检查坐标，或简单打印确认
                logger.success("当前云台位置已稳定。")
                return True

        except Exception as e:
            logger.exception(f"网络异常: {e}")

    def one_push_focus(self, channel=1):
        """一键自动聚焦（触发摄像头自动寻找最清晰点）"""
        # 部分相机型号不支持
        # 注意：部分设备接口路径可能为 /ISAPI/System/Video/inputs/channels/[ID]/onePushFocus
        # 也有部分设备在 /ISAPI/Image/channels/[ID]/focus/onePush
        # url = f"{HIK_CONFIG.BASE_URL}/System/Video/inputs/channels/{channel}/onePushFocus"
        url = f"{HIK_CONFIG.BASE_URL}/Image/channels/{channel}/focus/onePush"
        try:
            # 该接口通常不需要 Data 体，直接发送空 PUT 即可
            resp = self.session.put(url, timeout=10)
            if resp.status_code == 200:
                logger.info(f"正在自动聚焦（通道 {channel}）...")
                return True
            else:
                logger.warning(f"自动聚焦触发失败: {resp.status_code}")
        except Exception as e:
            logger.exception(f"自动聚焦触发失败: {e}")
            return False

    def manual_focus(self, channel=1, direction="forward", speed=4):
        """
        手动聚焦调整
            direction: "forward"(远), "backward"(近), "stop"(停止)
        """
        # 部分相机型号不支持
        url = f"{HIK_CONFIG.BASE_URL}/PTZCtrl/channels/{channel}/focus"
        val = (
            0 if direction == "stop" else (speed if direction == "forward" else -speed)
        )
        xml_data = f'<?xml version="1.0" encoding="UTF-8"?><FocusData><focus>{val}</focus></FocusData>'

        self.session.put(url, data=xml_data, timeout=5)
        logger.info(f"手动聚焦: {direction}")

    def set_focus_value(self, channel=1, focus_value=60):
        """
        通过直接数值控制聚焦
        :param channel: 通道号，默认 1
        :param focus_value: 聚焦数值（步进值或绝对位置，根据设备固件定义）
        """
        url = f"{HIK_CONFIG.BASE_URL}/System/Video/inputs/channels/{channel}/focus"

        # 构造 XML 数据体
        xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
        <FocusData version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">
            <focus>{focus_value}</focus>
        </FocusData>"""

        try:
            response = self.session.put(
                url,
                data=xml_data.encode("utf-8"),
                headers={"Content-Type": "application/xml"},
                timeout=5,
            )

            if response.status_code == 200:
                logger.success(f"聚焦数值 {focus_value} 已成功发送至通道 {channel}")
                return True
            else:
                logger.error(
                    f"聚焦设置失败，状态码: {response.status_code}，响应内容: {response.text}"
                )
                return False

        except Exception as e:
            logger.exception(f"聚焦设置失败: {e}")
            return False

    def set_focus_configuration(
        self,
        channel=1,
        mode="AUTO",
        limited=300,
    ):
        """
        设置聚焦模式配置
        :param channel: 通道号，默认 1
        :param mode: 聚焦模式，可选 MANUAL / SEMIAUTOMATIC / AUTO
        :param limited: 聚焦限制值，最大值65535
        """
        normalized_focus_style = str(mode).upper()
        if normalized_focus_style not in self.VALID_FOCUS_STYLES:
            logger.error(
                f"不支持的聚焦模式: {mode}，仅支持 {sorted(self.VALID_FOCUS_STYLES)}"
            )
            return False

        try:
            normalized_focus_limited = int(limited)
        except (TypeError, ValueError):
            logger.error(f"limited 必须为整数，当前值: {limited}")
            return False

        url = f"{HIK_CONFIG.BASE_URL}/Image/channels/{channel}/focusConfiguration"
        xml_data = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<FocusConfiguration>"
            f"<focusStyle>{normalized_focus_style}</focusStyle>"
            f"<focusLimited>{normalized_focus_limited}</focusLimited>"
            "</FocusConfiguration>"
        )

        try:
            response = self.session.put(
                url,
                data=xml_data.encode("utf-8"),
                headers={"Content-Type": "application/xml"},
                timeout=5,
            )

            if response.status_code == 200:
                logger.success(
                    f"聚焦配置已更新 -> "
                    f"模式={normalized_focus_style}, "
                    f"限制值={normalized_focus_limited}"
                )
                return True

            logger.error(
                f"聚焦参数设置失败，状态码: {response.status_code}，响应内容：{response.text}"
            )
            return False
        except Exception as e:
            logger.exception(f"聚焦参数设置失败: {e}")
            return False

    def set_color_configuration(
        self, channel=1, brightness=50, contrast=50, saturation=30
    ):
        """
        调整色彩参数配置
        :param brightness: 亮度 (0-100)
        :param contrast: 对比度 (0-100)
        :param saturation: 饱和度 (0-100)
        """
        url = f"{HIK_CONFIG.BASE_URL}/Image/channels/{channel}/color"

        xml_data = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Color version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
            f"<brightnessLevel>{brightness}</brightnessLevel>"
            f"<contrastLevel>{contrast}</contrastLevel>"
            f"<saturationLevel>{saturation}</saturationLevel>"
            "</Color>"
        )
        headers = {"Content-Type": "application/xml"}

        try:
            response = self.session.put(url, data=xml_data, headers=headers, timeout=5)

            if response.status_code == 200:
                logger.success(
                    f"色彩参数已更新 -> 亮度={brightness}, 对比度={contrast}, 饱和度={saturation}"
                )
                return True
            else:
                logger.error(
                    f"色彩参数设置失败，状态码: {response.status_code}，响应内容：{response.text}"
                )
                return False
        except Exception as e:
            logger.exception(f"色彩参数设置失败: {e}")
            return False


if __name__ == "__main__":
    # from inspection_robot.utils import save_bytes_to_path

    channel = HIK_CONFIG.CHANNEL

    cam = HikCamera(HIK_CONFIG.IP, HIK_CONFIG.USER, HIK_CONFIG.PASSWORD)
    cam.get_device_info()
    presets = cam.get_preset_list()
    print(cam.build_inspection_point_dict(presets))
    print(cam.build_preset_name_dict(presets))
    cam.get_ptz_status()

    cam.set_focus_value(channel, 60)

    # url = f"/PTZCtrl/channels/{channel}/capabilities"
    # result = cam.test_api(url)
    # print(url)
    # print(result)
    # print("\n")

    # url = f"/PTZCtrl/channels/{channel}/absoluteEx/capabilities"
    # result = cam.test_api(url)
    # print(url)
    # print(result)
    # print("\n")

    # url = f"/PTZCtrl/channels/{channel}/absoluteEx"
    # result = cam.test_api(url)
    # print(url)
    # print(result)
    # print("\n")

    # url = f"/PTZCtrl/channels/{channel}/absolute"
    # result = cam.test_api(url)
    # print(url)
    # print(result)
    # print("\n")

    # result = cam.get_snapshot()
    # if result is not None:
    #     save_bytes_to_path(result.content, "./result/test", result.content_type)

    # for _ in range(5):
    #     cam.goto_preset_with_check(channel, 2)
    #     time.sleep(1)
    #     cam.set_focus_value(channel, 60)
    #     time.sleep(2)

    #     cam.goto_preset_with_check(channel, 1)
    #     time.sleep(1)
    #     cam.set_focus_value(channel, 60)
    #     time.sleep(2)
