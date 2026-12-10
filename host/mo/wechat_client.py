#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""企业微信消息推送功能模块"""

import os
from pathlib import Path

import requests
import yaml

# ========== 配置项 ==========

WECHAT_WEBHOOK_URL = os.environ.get("WECHAT_WEBHOOK_URL", "")

PUSH_CONFIG_PATH = Path(__file__).resolve().parent / "wechat_push2.yaml"

# 已发送过的结果记录（避免重复发送）
_sent_results = set()


def load_push_config() -> dict:
    """读取企业微信推送筛选和范围配置"""
    try:
        with open(PUSH_CONFIG_PATH, "r", encoding="utf-8") as file:
            return yaml.safe_load(file) or {}
    except Exception as exc:
        print(f"读取企业微信推送配置失败: {exc}")
        return {}


def format_value(value) -> str:
    """格式化任意类型的值为字符串"""
    if value is None:
        return ""
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def filter_and_check_data(preset_name: str, data: list) -> list:
    """根据YAML筛选指定仪表，并完成正确范围判断"""
    config = load_push_config()
    selected_values = (
        config.get("presets", {})
        .get(preset_name, {})
        .get("selected_values", {})
    )

    if not selected_values:
        print(f"预置点 {preset_name} 未配置企业微信推送规则")
        return []

    # 按position建立索引，方便读取YAML中指定的数据
    data_index = {
        str(item.get("position")): item
        for item in data
        if isinstance(item, dict) and item.get("position") is not None
    }

    checked_data = []

    # 按YAML中的配置顺序输出
    for position, rule in selected_values.items():
        source_item = data_index.get(str(position), {})
        raw_value = source_item.get("value")
        value_str = format_value(raw_value)

        min_value = rule.get("min")
        max_value = rule.get("max")

        if not value_str or value_str.lower() in {"---", "none", "null"}:
            status = "未识别"
        else:
            try:
                number_value = float(value_str)
                if float(min_value) <= number_value <= float(max_value):
                    status = "正常"
                else:
                    status = "异常"
            except (TypeError, ValueError):
                status = "数据无效"

        checked_data.append({
            "position": str(position),
            "name": rule.get("name", str(position)),
            "value": raw_value,
            "min": min_value,
            "max": max_value,
            "status": status,
        })

    return checked_data


def has_valid_data(data: list) -> bool:
    """检查是否至少有一个可参与范围判断的识别数值"""
    return any(item.get("status") in {"正常", "异常"} for item in data)


def format_recognize_result(preset_name: str, data: list) -> str:
    """格式化识别值、正确范围和判断结果"""
    lines = ["仪表识别结果 - " + preset_name, "-" * 30]

    if not data:
        return "暂无识别结果"

    for item in data:
        position = item.get("position", "未知")
        name = item.get("name", position)
        value_str = format_value(item.get("value")) or "---"

        lines.append(f"{name}（{position}）")
        lines.append(f"识别值：{value_str}")
        lines.append(f"正确范围：{item.get('min')}～{item.get('max')}")
        lines.append(f"判断结果：{item.get('status', '未知')}")
        lines.append("")

    return "\n".join(lines).rstrip()


def send_to_wechat(content: str) -> bool:
    """发送消息到企业微信"""
    if not WECHAT_WEBHOOK_URL:
        print("未配置 WECHAT_WEBHOOK_URL，跳過微信通知")
        return False

    if not content.strip() or content == "暂无识别结果":
        print("无有效数据，跳过发送到企业微信")
        return False

    message = {
        "msgtype": "text",
        "text": {"content": content},
    }

    try:
        response = requests.post(
            WECHAT_WEBHOOK_URL,
            json=message,
            timeout=30,
        )
        result = response.json()

        if result.get("errcode") == 0:
            print("消息已发送到企业微信")
            return True

        print("企业微信发送失败: " + str(result.get("errmsg")))
        return False
    except Exception as exc:
        print("发送到企业微信出错: " + str(exc))
        return False


def notify_wechat(preset_name: str, data: list) -> tuple[bool, list]:
    """
    根据YAML筛选识别结果并通知企业微信。

    返回：
        (wechat_success, checked_data)

    checked_data 是已经经过 wechat_push2.yaml 筛选和范围判断后的结果，
    可直接提供给语音播报模块使用，避免重复判断。
    """
    checked_data = filter_and_check_data(preset_name, data)

    if not checked_data:
        print(f"预置点 {preset_name} 没有配置需要推送的数据")
        return False, []

    if not has_valid_data(checked_data):
        print(f"预置点 {preset_name} 无有效识别数据，跳过发送")
        # 即使企业微信不发送，也把处理后的结果返回给其他模块。
        return False, checked_data

    # 仅根据筛选后的结果去重
    result_id = preset_name + "_" + str(checked_data)
    if result_id in _sent_results:
        print(f"预置点 {preset_name} 的结果已发送过，跳过")
        # 微信去重不影响其他模块继续使用本次识别结果。
        return False, checked_data

    content = format_recognize_result(preset_name, checked_data)
    print(f"\n消息内容:\n{content}")

    if send_to_wechat(content):
        _sent_results.add(result_id)
        return True, checked_data

    return False, checked_data


def clear_history():
    """清除发送历史记录"""
    _sent_results.clear()
    print("已清除发送历史记录")
