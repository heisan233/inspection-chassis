import xml.etree.ElementTree as ET

import requests
from requests.auth import HTTPDigestAuth

from settings import camera, password

URL = f"http://{camera['ip']}/ISAPI/PTZCtrl/channels/{camera['channel']}/zoomFocus"
AUTH = HTTPDigestAuth(camera["user"], password)


def get_zoom_focus():
    response = requests.get(URL, auth=AUTH, timeout=6)
    response.raise_for_status()
    root = ET.fromstring(response.content)
    return tuple(int(root.findtext(".//{*}" + tag)) for tag in ("pqrsZoom", "mnstFocus"))


if __name__ == "__main__":
    zoom, focus = get_zoom_focus()
    print(f"Zoom: {zoom}  Focus: {focus}")
