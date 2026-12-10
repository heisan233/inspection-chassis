# Changelog

 该项目的所有显着变化都将记录在本文件中。
## [1.2.5]
### Added
- 支持中超360列车利达.

## [1.2.4]
### Fixed
- 优化框架性能

## [1.2.3]
### Fixed
- 优化框架逻辑并减少 CPU 使用量
- 解决一些已知问题

## [1.2.1]
### Fixed
- 修正 CustomMsg 格式消息的发布时间错误。

## [1.2.0]
### Added
- 修改帧分割逻辑。
- (Note!!) 在 Livox pointcloud2 (PointXYZRTLT) 格式中添加时间戳。 PointXYZRTL格式已经更新到PointXYZRTLT格式。 需要考虑兼容性。
### Fixed
- 改进对 gPTP 和 GPS 同步的支持.

---
## [1.1.3]
### Fixed
- ROS2 Humble中运行时提高性能.

---
## [1.1.2]
### Changed
- 将发布频率范围改为 0.5Hz ,10Hz].
### Fixed
- 修一个高点 CPU- 使用问题。

---
## [1.1.1]
### Added
-  在点云数据中提供有效的行号信息 MID-360 利达尔。
- 启用 IMU 默认。
### Changed
- 更新 README 略说.

---
## [1.0.0]
### Added
- 支持中超360利达.
- 支持乌班图 22.04  ROS2 谦.
- 支持多专题的虚构,主题名称的后缀对应每个Lidar的ip地址.
### Changed
-  删除嵌入式  SDK .
- 约束:Livox ROS 驱动 2个 ROS2  不支持信件的传递 PCL 原生数据类型.
### Fixed
- 修补 IMU 包丢失。
- 解决一些与livox ros 驱动程序的冲突。
- 固定  HAP  利达出版 PointCloud2 和 Custommsg 格式点云,无行号.
