import os

import requests

from ..processing.threshold import format_value

WECHAT_WEBHOOK_URL = os.getenv("WECHAT_WEBHOOK_URL")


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
            timeout=5,
        )
        result = response.json()

        if result.get("errcode") == 0:
            print("消息已发送到企业微信")
            return True

        print("企业微信发送失败: " + str(result.get("errmsg")))
        return False
    except requests.RequestException:
        print("企业微信请求失败")
        return False
