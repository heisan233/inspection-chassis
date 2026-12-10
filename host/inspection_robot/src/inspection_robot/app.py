"""检测服务入口。

该模块负责启动相机与模型，建立 ZMQ REP 服务端，并对外提供单个预置点检测能力：
1. 启动时读取相机预置点列表，并构建预置点名称到预置点 ID 的映射。
2. 等待外部通过 ZMQ 发送 {"preset_point": "<name>"} 请求。
3. 根据预置点名称切换相机云台、抓图并调用模型推理。
4. 将推理结果转换为 InspectionResponseData 列表后返回给调用方。
"""

import time
from pathlib import Path

import zmq

from inspection_robot.app_logger import logger
from inspection_robot.client import VMLocatorClient, VMModelClient, VMReaderClient
from inspection_robot.hik_camera import HikCamera
from inspection_robot.config import (
    DETECTION_IMAGE_DIR,
    HIK_CONFIG,
    IMAGE_ROTATION,
    PelcoDConfig,
    SAVE_DETECTION_IMAGE,
    VISION_PIPELINE_CONFIG_PATH,
    VM_LOCATOR_ZMQ_ADDRESS,
    VM_MODEL_ZMQ_ADDRESS,
    VM_READER_ZMQ_ADDRESS,
    ZMQ_BIND_ADDRESS,
    load_app_config,
)
from inspection_robot.interface import (
    CameraConfig,
    DetectMode,
    InspectionResponse,
    InspectionResponseData,
    RequestAction,
)
from inspection_robot.pelco_d import PelcoDController
from inspection_robot.utils import (
    image_bytes_to_base64,
    recv_request,
    send_response,
    save_bytes_to_path,
    termination_signals_as_keyboard_interrupt,
)
from inspection_robot.visual_servo import center_target, sort_targets
from inspection_robot.vision_adapter import VisionPipelineAdapter


def save_detection_image(image_data, preset_point):
    if not SAVE_DETECTION_IMAGE:
        return None

    try:
        timestamp = time.strftime("%Y%m%d%H%M%S")
        target_path = Path(DETECTION_IMAGE_DIR) / f"{preset_point}_{timestamp}"
        saved_path = save_bytes_to_path(
            image_data.content,
            target_path,
            getattr(image_data, "content_type", None),
        )
        logger.info(f"检测图片已保存: {saved_path}")
        return saved_path
    except Exception:
        logger.exception(f"检测图片保存失败: {preset_point}")
        return None


def inspect_point(
    vm_model: VMModelClient,
    vision_pipeline: VisionPipelineAdapter | None,
    cam: HikCamera,
    ptz: PelcoDController,
    preset_point,
    detect_mode: str,
    camera_config: CameraConfig | None = None,
    *,
    visual_servo: bool = False,
    locator_model: VMLocatorClient | None = None,
    reader_model: VMReaderClient | None = None,
    request_preset_point: str | None = None,
):
    if visual_servo:
        if locator_model is None or reader_model is None:
            raise ValueError("视觉伺服需要定位模型和读数模型")
        return inspect_point_with_visual_servo(
            locator_model,
            cam,
            ptz,
            preset_point,
            reader_model=reader_model,
        )

    return inspect_point_once(
        vm_model,
        vision_pipeline,
        cam,
        ptz,
        preset_point,
        detect_mode,
        camera_config,
        request_preset_point=request_preset_point,
    )


def inspect_point_once(
    vm_model: VMModelClient,
    vision_pipeline: VisionPipelineAdapter | None,
    cam: HikCamera,
    ptz: PelcoDController,
    preset_point,
    detect_mode: str,
    camera_config: CameraConfig | None = None,
    *,
    request_preset_point: str | None = None,
):
    """执行原有单次拍照检测流程。"""
    inspection_start_time = time.perf_counter()
    inference_result = []
    resolved_detect_mode = resolve_detect_mode(detect_mode)
    logger.info(f"点位{request_preset_point}({preset_point})开始检测")

    if camera_config is not None:
        # 调整聚焦配置
        if camera_config.focus is not None:
            cam.set_focus_configuration(
                HIK_CONFIG.CHANNEL,
                mode=camera_config.focus.style,
                limited=camera_config.focus.limited,
            )
            time.sleep(0.5)
            logger.info(f"点位{preset_point}已调整聚焦配置")
        # 调整色彩配置
        if camera_config.color is not None:
            cam.set_color_configuration(
                HIK_CONFIG.CHANNEL,
                brightness=camera_config.color.brightness,
                contrast=camera_config.color.contrast,
                saturation=camera_config.color.saturation,
            )
            time.sleep(0.5)
            logger.info(f"点位{preset_point}已调整色彩配置")
    # 切换预置点，检测当前巡检点位的每个拍照点位
    cam.goto_preset_with_check(HIK_CONFIG.CHANNEL, preset_point)
    time.sleep(2)
    # cam.get_ptz_status()
    ptz.query_position()
    cam.set_focus_value(HIK_CONFIG.CHANNEL, 60)
    time.sleep(5)
    image_data = cam.get_snapshot(HIK_CONFIG.CHANNEL, 1)
    if image_data:
        image_bytes = image_data.content
        if resolved_detect_mode is DetectMode.VM:
            inference_result = infer_by_vm(
                vm_model,
                image_bytes_to_base64(image_bytes),
                preset_point=request_preset_point,
            )
        elif resolved_detect_mode is DetectMode.VISION:
            assert vision_pipeline is not None
            rotation = (
                IMAGE_ROTATION.get(request_preset_point)
                if request_preset_point
                else None
            )
            inference_result = infer_by_vision(
                vision_pipeline,
                image_bytes,
                rotation_degrees=rotation,
            )
        save_detection_image(image_data, preset_point)
    inspection_duration = time.perf_counter() - inspection_start_time
    logger.info(
        f"点位{preset_point}检测完成；检测结果：{inference_result}；耗时：{inspection_duration:.2f}s"
    )
    return inference_result


def inspect_point_with_visual_servo(
    locator_model,
    cam: HikCamera,
    ptz: PelcoDController,
    preset_point,
    *,
    reader_model=None,
):
    """先定位多个表头，再逐个视觉伺服居中拍照和读数。"""
    if reader_model is None:
        reader_model = locator_model

    cam.goto_preset_with_check(HIK_CONFIG.CHANNEL, preset_point)
    time.sleep(0.5)

    wide_snapshot = cam.get_snapshot(HIK_CONFIG.CHANNEL, 1)
    if wide_snapshot is None:
        return []

    wide_image_b64 = image_bytes_to_base64(wide_snapshot.content)
    targets = sort_targets(locator_model.locate(wide_image_b64))
    inspection_data = []

    for index, target in enumerate(targets, start=1):
        centered_snapshot = center_target(cam, ptz, locator_model, target)
        if centered_snapshot is None:
            continue

        save_detection_image(centered_snapshot, f"{preset_point}_{index}")
        centered_image_b64 = image_bytes_to_base64(centered_snapshot.content)
        reading = reader_model.read(centered_image_b64)
        if reading is None:
            continue

        inspection_data.append(reading)

    return inspection_data


def infer_by_vm(
    model: VMModelClient,
    image_b64: str,
    *,
    preset_point: str | None = None,
):
    """通过 VM 模型检测并返回巡检推理结果"""
    inference_start_time = time.perf_counter()
    result = model.infer(image_b64, preset_point=preset_point)
    inference_duration = time.perf_counter() - inference_start_time
    logger.info(f"VM推理完成，耗时 {inference_duration:.2f}s")
    return result


def infer_by_vision(
    pipeline: VisionPipelineAdapter,
    image_bytes: bytes,
    *,
    rotation_degrees: float | None = None,
):
    """通过本地 inspection_vision 流水线检测并返回巡检推理结果"""
    inference_start_time = time.perf_counter()
    result = pipeline.infer(image_bytes, rotation_degrees=rotation_degrees)
    inference_duration = time.perf_counter() - inference_start_time
    logger.info(f"InspectionVision推理完成，耗时 {inference_duration:.2f}s")
    return result


def resolve_preset_point(cam: HikCamera, preset_name_dict: dict, preset_name: str):
    """解析预置点名称，未命中时刷新一次预置点字典。"""
    preset_point = preset_name_dict.get(preset_name)
    if preset_point is not None:
        return preset_point, preset_name_dict

    logger.info("无此预置点，重新获取预置点数据")
    presets = cam.get_preset_list()
    refreshed_preset_name_dict = cam.build_preset_name_dict(presets)
    return refreshed_preset_name_dict.get(preset_name), refreshed_preset_name_dict


def resolve_detect_mode(detect_mode: str) -> DetectMode:
    try:
        return DetectMode(detect_mode)
    except ValueError as exc:
        raise ValueError(f"无效检测模式{detect_mode}") from exc


def run_hardware_self_test(ptz: PelcoDController):
    return ptz.trigger_hardware_self_test(30)


def format_hardware_self_test_message(result):
    x_pos, y_pos, z_pos = result
    return f"硬件自检完成: X={x_pos}, Y={y_pos}, Z={z_pos}"


def launch(config_path: str | None = None):
    if config_path:
        loaded = load_app_config(config_path)
        logger.info(f"已加载配置文件: {loaded}")

    cam = None
    ptz = None
    vm_client = None
    vision_pipeline = None
    locator_client = None
    reader_client = None
    context = None
    socket = None

    with termination_signals_as_keyboard_interrupt():
        try:
            logger.info("启动服务")
            cam = HikCamera(HIK_CONFIG.IP, HIK_CONFIG.USER, HIK_CONFIG.PASSWORD)
            cam.wait_until_isapi_available(600)
            cam.get_device_info()
            presets = cam.get_preset_list()
            preset_name_dict = cam.build_preset_name_dict(presets)
            cam.set_focus_configuration(HIK_CONFIG.CHANNEL, "AUTO", 300)
            logger.info(f"{preset_name_dict}")
            logger.info("相机初始化完成")

            ptz = PelcoDController(
                port=PelcoDConfig.PORT,
                baudrate=PelcoDConfig.BAUDRATE,
                address=PelcoDConfig.ADDRESS,
            )
            logger.info("PTZ初始化完成")

            vm_client = VMModelClient(VM_MODEL_ZMQ_ADDRESS)
            logger.info("模型初始化完成")

            context = zmq.Context()
            socket = context.socket(zmq.REP)
            socket.bind(ZMQ_BIND_ADDRESS)
            logger.info(f"ZMQ REP服务已启动，监听地址: {ZMQ_BIND_ADDRESS}")

            while True:
                try:
                    request = recv_request(socket)
                    if request.action == RequestAction.HARDWARE_SELF_TEST.value:
                        result = run_hardware_self_test(ptz)
                        send_response(
                            socket,
                            InspectionResponse(
                                code=0,
                                data=[],
                                message=format_hardware_self_test_message(result),
                            ),
                        )
                        continue

                    if request.action != RequestAction.INSPECT.value:
                        send_response(
                            socket,
                            InspectionResponse(
                                code=1,
                                data=[],
                                message=f"无效请求动作{request.action}",
                            ),
                        )
                        continue

                    preset_point, preset_name_dict = resolve_preset_point(
                        cam,
                        preset_name_dict,
                        request.preset_point,
                    )
                    if preset_point is None:
                        send_response(
                            socket,
                            InspectionResponse(
                                code=1,
                                data=[],
                                message=f"无此预置点{request.preset_point}",
                            ),
                        )
                        logger.warning("无此预置点，不进行检测")
                        continue

                    logger.info(f"接收到请求数据{request}, 转换为点位{preset_point}")
                    if request.visual_servo and locator_client is None:
                        locator_client = VMLocatorClient(VM_LOCATOR_ZMQ_ADDRESS)
                    if request.visual_servo and reader_client is None:
                        reader_client = VMReaderClient(VM_READER_ZMQ_ADDRESS)
                    if (
                        request.detect_mode == DetectMode.VISION.value
                        and vision_pipeline is None
                    ):
                        vision_pipeline = VisionPipelineAdapter(
                            VISION_PIPELINE_CONFIG_PATH
                        )
                        logger.info("InspectionVision 流水线初始化完成")
                    inspection_data = inspect_point(
                        vm_client,
                        vision_pipeline,
                        cam,
                        ptz,
                        preset_point,
                        request.detect_mode,
                        request.camera,
                        visual_servo=request.visual_servo,
                        locator_model=locator_client,
                        reader_model=reader_client,
                        request_preset_point=request.preset_point,
                    )
                    send_response(
                        socket,
                        InspectionResponse(
                            code=0,
                            data=inspection_data,
                            message="",
                        ),
                    )
                except Exception as e:
                    logger.exception(f"巡检请求处理失败: {e}")
                    send_response(
                        socket,
                        InspectionResponse(
                            code=1,
                            data=[],
                            message=str(e),
                        ),
                    )
        except KeyboardInterrupt:
            logger.info("收到中断信号，准备退出服务")
        finally:
            if socket is not None:
                socket.close(0)
            if context is not None:
                context.term()
            if vm_client is not None:
                vm_client.close()
            if locator_client is not None:
                locator_client.close()
            if reader_client is not None:
                reader_client.close()
            if ptz is not None:
                ptz.close()
            if cam is not None:
                cam.close()
            logger.complete()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="inspection-robot")
    parser.add_argument(
        "-c",
        "--config",
        help="配置文件路径 (优先级高于环境变量 INSPECTION_ROBOT_CONFIG)",
    )
    args = parser.parse_args()
    launch(config_path=args.config)
