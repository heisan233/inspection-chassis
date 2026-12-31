# 现场调试工具

[返回首页](../README.md) · [首次构建](deployment.md#调试工具部署与验收) · [恢复巡检](#恢复巡检)

三个工具独立运行，默认不开机自启。以下命令在机器人终端执行。首次使用先按[部署说明](deployment.md#调试工具部署与验收)构建镜像。

## 进入调试

```bash
cd /mnt/nvme2t/inspection_chassis
./scripts/mode.sh status
```

确认任务为 `IDLE`、`active` 为 `null`，机器人已停稳且没有其他导航目标。执行中或暂停中的任务会阻止切换。如需取消任务，先执行 `./scripts/inspection stop`，等待任务结束后再检查状态。

进入调试时，脚本先确认 manager 空闲并禁止新任务，再停止 manager 和 control。视觉和语音服务保持运行。宿主机 bridge 可继续待命，调试时禁止新建巡检导航会话。按需选择一条命令。

| 用途 | 命令 |
| --- | --- |
| 自动启动[状态网页（8001）](#状态网页)和[相机预览（8000）](#相机调试) | `./scripts/mode.sh debug` |
| 只切换模式，不自动启动网页。可按需[采集点位](#采集点位)或[调试相机](#相机调试) | `./scripts/mode.sh debug --tools-only` |

默认命令会先检查两个网页服务的镜像，缺少任一镜像时会在停止巡检服务前退出。切换成功后，在机器人浏览器打开终端显示的地址。采点工具仍需手动启动。

## 状态网页

在机器人浏览器打开[机器人仪表盘（8001）](http://127.0.0.1:8001/robot/dashboard)，查看电池、升降位置和底盘速度指令。网页显示的是指令值，实际速度需另行确认。默认 `ENABLE_MOTION=false`，仅可查看。

**启用手动控制后，关闭网页或网络断开不会自动停车。** 底盘点击方向键后持续移动，再点同一方向或停止键结束。升降会持续到停止、触发限位或反馈超时。指定目标高度后，退出网页不会取消目标，需确认升降已停稳。

## 采集点位

确认定位系统持续发布 `map → base_link`，在交互终端运行以下命令。

```bash
docker compose run --rm point-collector
```

按 **空格** 保存位置和朝向，按 **Ctrl+C** 退出。定位缺失或过期时不会保存。记录追加到 `${DATA_ROOT}/tools/points/2.yaml`，核对预置点和升降高度后再更新现场路线 `routes.yaml`。

## 相机调试

执行 `./scripts/mode.sh debug` 后可直接打开实时预览。相机连接可能需要几秒钟。

| 操作 | 命令或入口 |
| --- | --- |
| 查看画面、拍照 | [实时预览（8000）](http://127.0.0.1:8000/) |
| 单独启动预览（使用 `--tools-only` 或手动停止预览后） | `docker compose up -d --no-build camera-tools` |
| 查询变倍与焦距 | `docker compose run --rm camera-tools python3 focus.py` |
| 设置焦距 | `docker compose run --rm camera-tools python3 set_focus.py <目标焦距>` |
| 停止预览 | `docker compose stop camera-tools` |

点击 **拍摄照片** 后，原图保存在机器人 `${DATA_ROOT}/tools/photos/`，网页显示完整文件路径。按项目模板配置时，目录是 `/mnt/nvme2t/inspection_chassis/data/tools/photos/`。只有点击 **另存一份到本机** 才会下载副本，副本位置由浏览器设置决定。

调焦可独立运行，请将 `<目标焦距>` 替换为设备支持的数值。退出后焦距不会自动还原。

设置云台预置点请单独登录[海康相机管理页](http://192.168.192.19/doc/index.html#/portal/login)，无需启动预览或状态网页。

## 恢复巡检

请从整合仓库执行切换，沿用[地图巡检部署](navigation-manager.md#日常切换调试与巡检)的环境设置，确认宿主机 bridge 正在运行。恢复后由 manager 等待任务指令，沿用项目原有的硬件权限配置。

先停止手动运动，确认底盘和升降机构已停稳，退出采点及调焦命令，再执行以下命令。

```bash
./scripts/mode.sh inspection
./scripts/mode.sh status
```

脚本先检查 bridge、目录和本机镜像，再关闭调试服务，依次重建整合版 control 和 manager，并核对运行权限。恢复后进入待命，不会自动发起任务。调试期间重启机器人后也需手动恢复。切换失败时，按[模式切换排查](deployment.md#模式切换排查)处理。
