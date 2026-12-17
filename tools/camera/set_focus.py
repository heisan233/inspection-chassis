import argparse

import requests

from focus import AUTH, URL, get_zoom_focus


def set_focus(value):
    zoom, previous = get_zoom_focus()
    print(f"Zoom: {zoom}  Focus: {previous} -> {value}")
    xml = (
        '<ZoomFocus version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
        f"<pqrsZoom>{zoom}</pqrsZoom><mnstFocus>{value}</mnstFocus></ZoomFocus>"
    )
    response = requests.put(URL, data=xml, auth=AUTH, timeout=6,
                            headers={"Content-Type": "application/xml"})
    response.raise_for_status()
    _, current = get_zoom_focus()
    print(f"Focus: {current}")
    if current != value:
        raise SystemExit("实际焦距与目标不一致，请检查相机状态")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="保留当前变倍值，仅设置焦距")
    parser.add_argument("focus", type=int)
    args = parser.parse_args()
    if not 0 <= args.focus <= 65535:
        parser.error("焦距必须在 0 到 65535 之间")
    set_focus(args.focus)
