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


def filter_and_check_data(preset_name: str, data: list, config: dict) -> list:
    """根据YAML筛选指定仪表，并完成正确范围判断"""
    selected_values = config.get("presets", {}).get(preset_name, {}).get("selected_values", {})

    if not selected_values:
        print(f"预置点 {preset_name} 未配置阈值规则")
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

        checked_data.append(
            {
                "position": str(position),
                "name": rule.get("name", str(position)),
                "value": raw_value,
                "min": min_value,
                "max": max_value,
                "status": status,
            }
        )

    return checked_data
