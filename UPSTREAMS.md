# 深圳巡檢底盤源碼快照

這份目錄以深圳實車 `192.168.0.160` 的工作樹為來源。`services/navigation/Dockerfile` 收錄 ROG 的 ROS 2 Humble 基礎 Dockerfile。導航及 YOLO 的正式容器建置規格待實作。

| 本機模組 | 實車來源 | 原倉庫和基準提交 |
| --- | --- | --- |
| `host/mo` | `/home/hkc/mo` | 頂層工作樹沒有查到 Git 倉庫。 |
| `services/navigation/ws_nav/src` | `/mnt/nvme2t/liyihan/work/nav/ws_nav/src` | [robot_nav_ros2](https://git.uue.me/one/robot_nav_ros2)，`11842d2`。 |
| `host/inspection_robot` | `/mnt/nvme2t/liyihan/work/inspection_robot` | [inspection_robot](https://git.uue.me/one/inspection_robot)，`f992f0b`。 |
| `services/yolo/inspection_vision` | YOLO 子模組 | [inspection_vision](https://git.uue.me/one/inspection_vision)，`cf6070bc72cf3eebbd3ec9713f9c86d3f4f308f2`。 |
| `host/ros2-ethercat/src` | `/home/hkc/wangpeng/ros2-ethercat/src` | 遠端參考 [HKC-Robot](https://gitee.com/MrLisixi/hkc-robot)，工作樹尚無提交。內嵌 [EtherCAT 驅動](https://github.com/ICube-Robotics/ethercat_driver_ros2) 為 `52be2c2`，內嵌 [VDA5050](https://github.com/vda5050/vda5050) 為 `7bbe550`。 |

## 本機目錄安排

`services/navigation` 和 `services/yolo` 各自維護源碼與建置設定。`services/navigation/Dockerfile` 是現有 Humble 基礎映像的建置檔；YOLO 的 Dockerfile 由該模組的開發者建立。相機、巡檢和底盤程式集中在 `host/`。

`host/inspection_robot/inspection_vision` 是指向 `services/yolo/inspection_vision` 的相對連結，供目前仍直接讀取 YOLO 套件的巡檢和相機網頁使用。權重與模型設定的正式位置在 `services/yolo/inspection_vision`。

`deploy/systemd/` 和 `host/mo/navigation-app.desktop` 保留舊車上的部署設定做比對。從本機新目錄執行巡檢 shell 入口時，它會從 `services/navigation/ws_nav` 尋找導航建置產物，可用 `NAV_WS_DIR` 指定其他工作區。

## 實車啟動入口

- 桌面捷徑執行 `host/mo/start_navigation_app_9_19.sh`。它會呼叫 `motion_homing923.py`，預設從 `shenzhen_exhibition.yaml` 讀取五個點位，並啟動語音節點。既有 RViz 捷徑指向 `services/navigation/ws_nav/src/navigation/rviz/navigation.rviz`。
- `nav-core.service` 執行 `services/navigation/ws_nav/src/scripts/nav.sh`，使用 `mid360s_robot`、`mid360s.yaml` 和 `Exhibition_1`。快照保留實車的現場修改，也包含正在使用的未追蹤腳本 `services/navigation/ws_nav/src/navigation/scripts/publish_initial_pose.py`。
- `inspection-robot.service` 執行 `host/inspection_robot/launch.sh`。桌面巡檢程式以 ZeroMQ 請求辨識並指定 `VISION` 模式。YOLO 子模組的源碼已展開為普通目錄，原始版本見上表。
- `ros2-tc-motor.service` 從實車的 `host/ros2-ethercat` 工作區啟動。底盤與導航在實車使用 Fast DDS、DDS 網域 `30` 和 UDPv4 配置。

## 部署設定

`deploy/systemd` 和 `deploy/host` 包含與此專案有關的個別 `.example` 檔案。它們保留實車的啟動順序、設定和路徑供比對。部署前依目標機調整帳號、工作區、網卡及裝置設定。Ubuntu 和 Docker 的套件單元由主機安裝。實車的 EtherCAT 基本單元 `/lib/systemd/system/ethercat.service` 與 `/usr/local/sbin/ethercatctl` 查不到套件歸屬，實際安裝來源和版本待核對。

將 `host/inspection_robot/config/app.yaml.example` 複製成同目錄的 `app.yaml`，填入實際相機憑證。需要微信通知時，啟動前以 `WECHAT_WEBHOOK_URL` 環境變數提供網址。Jetson 以 ARM64 重新編譯導航工作區，ROG 的基礎 Dockerfile 可用於驗證 ROS 2 建置流程。

## 實車資產雜湊

以下為拉取時核對的 SHA-256。

```text
786f972f3ef291a4195ab32d8f7ffdf273f745bcc86baf37f218bac385e3ae21  services/navigation/ws_nav/src/navigation/maps/Exhibition_1.yaml
ec7701713997e818dac779565e36087997e9c1c4290280f9578596b07190a5bc  services/navigation/ws_nav/src/navigation/maps/Exhibition_1.pgm
9251339d78935b5bd9f62934b77dc4f8b9c0de7f5ce1ffe5949505846cf65ea9  services/navigation/ws_nav/src/navigation/maps/Exhibition_1.pcd
d3c7d9bb930208e9d858a7719c34410f2a1bf51e2e1184f6d93d15d7f9f052b2  services/yolo/inspection_vision/resource/m1.pt
5b3cb3193e5ef3a0bce961a296586e0ab38aff29c2e41bd06a3e169791d6245a  services/yolo/inspection_vision/resource/m2.pt
4e23497d4ba3c3c56c2c37b062e2bdceb1005fc89287a6efd20288219b0b3fde  services/yolo/inspection_vision/resource/m3.pt
2b719cb7523de421bfab47f12cc1101d8d5e724a26e457a8f3b4a9ac48eb197b  host/mo/shenzhen_exhibition.yaml
```
