import time

from .lift import POS_TOL, LiftNode

MOVE_EPSILON = 0.0001
FIRST_MOVE_TIMEOUT = 6.0
MOTION_STALL_TIMEOUT = 2.5

# 单次完整自检总超时
TOTAL_TIMEOUT = 30.0


class MotionNode(LiftNode):
    def move_lift_for_homing(
        self,
        target: float,
        stage_name: str,
        total_start_time: float,
    ) -> tuple[bool, str]:
        log = self.get_logger()

        if self.current_lift_position is None:
            return False, f"{stage_name}开始前当前位置为空"

        initial_position = self.current_lift_position
        last_moving_position = initial_position
        command_start_time = time.monotonic()
        last_motion_time = command_start_time
        motion_started = False

        log.info(f"开始{stage_name}")

        while True:
            now = time.monotonic()
            total_elapsed = now - total_start_time
            stage_elapsed = now - command_start_time

            if total_elapsed > TOTAL_TIMEOUT:
                self.hold_current_position()

                message = f"{stage_name}失败：自检总超时 {TOTAL_TIMEOUT:.1f}s"
                log.error(message)

                return False, message

            subscriber_count = self.lift_publisher.get_subscription_count()

            if subscriber_count <= 0:
                self.hold_current_position()

                message = f"{stage_name}失败：commands订阅者数量变为0"
                log.error(message)

                return False, message

            if not self.is_feedback_fresh():
                feedback_age = self.get_feedback_age()
                self.hold_current_position()

                message = f"{stage_name}失败：关节反馈不新鲜 | 反馈年龄={feedback_age}"
                log.error(message)

                return False, message

            self.send_target_position(target)
            self.spin(0.05)

            current_position = self.current_lift_position

            if current_position is None:
                self.hold_current_position()
                return False, f"{stage_name}过程中当前位置变为None"

            position_error = abs(current_position - target)
            total_displacement = abs(current_position - initial_position)
            incremental_displacement = abs(current_position - last_moving_position)

            if position_error < POS_TOL:
                self.send_target_position(target)

                message = f"✅ {stage_name}到位成功 | 耗时={stage_elapsed:.2f}s"
                log.info(message)

                return True, message

            if not motion_started and total_displacement >= MOVE_EPSILON:
                motion_started = True
                last_motion_time = now
                last_moving_position = current_position

            elif motion_started:
                if incremental_displacement >= MOVE_EPSILON:
                    last_motion_time = now
                    last_moving_position = current_position

                elif now - last_motion_time > MOTION_STALL_TIMEOUT:
                    self.hold_current_position()

                    message = (
                        f"{stage_name}失败：运动途中连续 "
                        f"{MOTION_STALL_TIMEOUT:.1f}s "
                        "无有效位置变化 | "
                        f"当前位置={current_position:.4f}, "
                        f"目标={target:.4f}"
                    )
                    log.error(message)

                    return False, message

            if not motion_started and stage_elapsed > FIRST_MOVE_TIMEOUT:
                self.hold_current_position()

                message = (
                    f"{stage_name}失败：发送目标后 "
                    f"{FIRST_MOVE_TIMEOUT:.1f}s 内未检测到运动 | "
                    f"初始={initial_position:.4f}, "
                    f"当前={current_position:.4f}, "
                    f"目标={target:.4f}, "
                    f"commands订阅者={subscriber_count}, "
                    f"反馈年龄={self.get_feedback_age():.3f}s"
                )
                log.error(message)

                return False, message

            time.sleep(0.05)

    def _single_homing_process(self) -> tuple[bool, str]:
        log = self.get_logger()
        total_start_time = time.monotonic()

        log.info("单次升降机自检流程开始")

        ready, ready_info = self.wait_for_lift_chain_ready()
        if not ready:
            return False, ready_info

        wakeup_ok, wakeup_info = self.wakeup_lift_control_chain()
        if not wakeup_ok:
            self.hold_current_position()
            return False, wakeup_info

        success, info = self.move_lift_for_homing(
            self.lift["top"],
            "自检阶段1：上升到最高点",
            total_start_time,
        )
        if not success:
            return False, info

        hold_start = time.monotonic()
        while time.monotonic() - hold_start < 0.5:
            self.send_target_position(self.lift["top"])
            self.spin(0.05)
            time.sleep(0.05)

        success, info = self.move_lift_for_homing(
            self.lift["home"],
            "自检阶段2：下降到最低点",
            total_start_time,
        )
        if not success:
            return False, info

        finish_message = "✅ 升降机完整自检成功"
        log.info(finish_message)

        return True, finish_message

    def home(self):
        try:
            success, detail = self._single_homing_process()
            if not success:
                raise RuntimeError(detail)
        except Exception:
            if self.is_feedback_fresh():
                self.hold_current_position()
            raise
