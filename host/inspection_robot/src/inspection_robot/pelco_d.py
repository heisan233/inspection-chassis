import time
import serial

from inspection_robot.app_logger import logger


class PelcoDController:
    """
    基于 PELCO-D 标准协议的 RS485 球机控制器
    支持硬件接口: 9600bps, 8N1 [cite: 2, 3, 4, 5]
    """

    def __init__(self, port="/dev/ttyUSB0", baudrate=9600, address=0x01):
        """
        初始化串口与球机地址
        :param port: 串口设备路径 (Windows如 'COM3', Linux如 '/dev/ttyUSB0')
        :param address: 解码器地址，范围 0x00~0xFF [cite: 10]
        """
        try:
            self.ser = serial.Serial(
                port=port,
                baudrate=baudrate,  # 波特率 9600bps [cite: 2]
                bytesize=serial.EIGHTBITS,  # 数据位 8位 [cite: 3]
                stopbits=serial.STOPBITS_ONE,  # 停止位 1位 [cite: 4]
                parity=serial.PARITY_NONE,  # 无校验位 [cite: 5]
                timeout=0.5,
            )
            self.address = address
            logger.success(f"成功打开串口 {port}，目标球机地址: {hex(address)}")
        except Exception as e:
            logger.error(f"串口打开失败: {e}")

    def _calculate_sum(self, data_list):
        """计算累加校验字节 (字节2到字节6的累加和)"""
        return sum(data_list) & 0xFF

    def _send_command(self, cmd1, cmd2, data1, data2):
        """构建并发送 7 字节 PELCO-D 指令 [cite: 7, 8]"""
        # 字节1: 同步头 0xFF [cite: 9]
        # 字节2: 地址 [cite: 10]
        # 字节3-4: 命令 [cite: 12]
        # 字节5-6: 数据 [cite: 12]
        body = [self.address, cmd1, cmd2, data1, data2]
        checksum = self._calculate_sum(body)  # 字节7: 校验码

        packet = bytearray([0xFF] + body + [checksum])
        self.ser.write(packet)
        return packet

    def _wait_for_response(self, expected_cmd2):
        """处理 RS485 半双工应答读取"""
        time.sleep(0.1)  # 给予球机足够的计算与回发时间
        response = self.ser.read(7)
        if len(response) == 7 and response[3] == expected_cmd2:
            return response
        return None

    def set_position(self, x_angle, y_angle, z_zoom):
        """设置水平坐标、垂直坐标和镜头变倍。"""
        self.set_x_angle(x_angle)
        self.set_y_angle(y_angle)
        self.set_z_zoom(z_zoom)

    def query_position(self):
        """查询水平坐标、垂直坐标和镜头变倍。"""
        curr_x = self.query_x_angle()
        curr_y = self.query_y_angle()
        curr_z = self.query_z_zoom()
        logger.info(f"当前位置：水平: {curr_x}°；垂直: {curr_y}°；变倍: {curr_z}X")
        return curr_x, curr_y, curr_z

    # --- 水平坐标 (X) 控制 ---

    def set_x_angle(self, angle):
        """
        设置水平坐标 (0.00~359.99度) [cite: 20]
        对应数值: 0~35999 [cite: 20]
        """
        val = int(angle * 100)
        xh, xl = divmod(val, 256)
        self._send_command(0x00, 0x4B, xh, xl)  # 设置指令 0x4B [cite: 40]
        logger.info(f"设置水平角度为: {angle}° (Hex: {hex(xh)}, {hex(xl)})")

    def query_x_angle(self):
        """查询水平坐标，返回角度值 [cite: 17]"""
        self._send_command(0x00, 0x51, 0x00, 0x00)  # 查询指令 0x51 [cite: 18]
        res = self._wait_for_response(0x59)  # 应答标志 0x59 [cite: 19]
        if res:
            return ((res[4] << 8) + res[5]) / 100.0
        return None

    # --- 垂直坐标 (Y) 控制 ---

    def set_y_angle(self, angle):
        """
        设置垂直坐标 (25.00 ~ -90.00度) [cite: 27]
        对应数值: 2500~27000 [cite: 27]
        注: 水平为0度，向下为正(0~90)，向上为负/270度方向 [cite: 28]
        """
        val = int(angle * 100)
        yh, yl = divmod(val, 256)
        self._send_command(0x00, 0x4D, yh, yl)  # 设置指令 0x4D [cite: 43]
        logger.info(f"设置垂直角度为: {angle}°")

    def query_y_angle(self):
        """查询垂直坐标 [cite: 24]"""
        self._send_command(0x00, 0x53, 0x00, 0x00)  # 查询指令 0x53 [cite: 25]
        res = self._wait_for_response(0x5B)  # 应答标志 0x5B [cite: 26]
        if res:
            return ((res[4] << 8) + res[5]) / 100.0
        return None

    # --- 变倍坐标 (Z) 控制 ---

    def set_z_zoom(self, zoom):
        """
        设置镜头变倍 (1.00~20.00倍) [cite: 35]
        对应数值: 100~2000 [cite: 35]
        """
        val = int(zoom * 100)
        zh, zl = divmod(val, 256)
        self._send_command(0x00, 0x4F, zh, zl)  # 设置指令 0x4F [cite: 46]
        logger.info(f"设置变倍为: {zoom}X")

    def query_z_zoom(self):
        """查询变倍坐标 [cite: 31]"""
        self._send_command(0x00, 0x55, 0x00, 0x00)  # 查询指令 0x55 [cite: 32]
        res = self._wait_for_response(0x5D)  # 应答标志 0x5D [cite: 33]
        if res:
            return ((res[4] << 8) + res[5]) / 100.0
        return None

    def perform_full_self_test(self):
        """
        全轴自检：验证 X、Y、Z 三轴是否都能准确到达指定位置
        """
        # 定义测试目标点
        test_targets = {
            "X": {
                "angle": 0.0,
                "query": self.query_x_angle,
                "set": self.set_x_angle,
                "tol": 1.0,
            },
            "Y": {
                "angle": 0.0,
                "query": self.query_y_angle,
                "set": self.set_y_angle,
                "tol": 1.0,
            },
            "Z": {
                "angle": 1.0,
                "query": self.query_z_zoom,
                "set": self.set_z_zoom,
                "tol": 0.1,
            },
        }

        logger.info("开始全轴自检...")

        for axis, params in test_targets.items():
            logger.info(f"正在校验 {axis} 轴...")

            # 发送设置指令
            params["set"](params["angle"])
            time.sleep(2)  # 等待机械转动到位

            # 回读坐标进行比对
            current_val = params["query"]()

            if current_val is None:
                logger.error(f" 失败：{axis} 轴通信超时")
                return False

            # 计算误差 (当前值与目标值的绝对差值)
            error = abs(current_val - params["angle"])
            if error <= params["tol"]:
                logger.info(f" 正常 (当前: {current_val})")
            else:
                logger.error(
                    f" 异常：误差过大 (当前: {current_val}, 预期: {params['angle']})"
                )
                return False

        logger.success("全轴自检完成！")
        return True

    def trigger_hardware_self_test(self, wait_time=15):
        """
        触发硬件自检并在一行内回读打印 X/Y/Z 坐标 [cite: 16]
        指令: FF 01 00 0F 00 00 10
        :param wait_time: 预计球机完成物理旋转所需的等待时间（秒）
        """
        # 发送触发指令 (Cmd2: 0x0F)
        # 字节1-7: 同步头, 地址, Cmd1, Cmd2, Data1, Data2, Sum [cite: 8, 9]
        self._send_command(0x00, 0x0F, 0x00, 0x00)
        logger.info(
            f"--- 地址 {hex(self.address)} 硬件自检触发成功，等待 {wait_time}s 复位... ---"
        )

        # 等待物理动作完成
        time.sleep(wait_time)

        # 顺序查询三轴位置 [cite: 17, 24, 31]
        # 每次查询后微调等待时间以符合半双工通信要求
        x_pos = self.query_x_angle()
        time.sleep(0.1)
        y_pos = self.query_y_angle()
        time.sleep(0.1)
        z_pos = self.query_z_zoom()

        # 数值范围: X(0.00-359.99), Y(25.00--90.00), Z(1.00-20.00) [cite: 20, 27, 35]
        res_x = f"{x_pos:.2f}°" if x_pos is not None else "N/A"
        res_y = f"{y_pos:.2f}°" if y_pos is not None else "N/A"
        res_z = f"{z_pos:.2f}X" if z_pos is not None else "N/A"

        logger.info(f"自检结果: [水平 X: {res_x}] [垂直 Y: {res_y}] [变倍 Z: {res_z}]")

        return x_pos, y_pos, z_pos

    def close(self):
        """关闭串口"""
        self.ser.close()


if __name__ == "__main__":
    from inspection_robot.config import PelcoDConfig

    # 实例化控制器 (请根据实际情况修改端口号)
    ptz = PelcoDController(
        port=PelcoDConfig.PORT,
        baudrate=PelcoDConfig.BAUDRATE,
        address=PelcoDConfig.ADDRESS,
    )

    # # 设置坐标
    # ptz.set_x_angle(90.00)  # 水平转到 90度
    # ptz.set_y_angle(10.00)  # 垂直转到 10度
    # ptz.set_z_zoom(5.50)  # 变倍设为 5.5倍
    #
    # time.sleep(2)  # 等待球机转动到位

    # 查询当前坐标
    curr_x = ptz.query_x_angle()
    curr_y = ptz.query_y_angle()
    curr_z = ptz.query_z_zoom()

    print(f"\n当前球机状态:")
    print(f"水平角度: {curr_x}°")
    print(f"垂直角度: {curr_y}°")
    print(f"当前变倍: {curr_z}X")

    # ptz.perform_full_self_test()
    ptz.trigger_hardware_self_test(90)

    ptz.close()
