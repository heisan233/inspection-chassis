# ethercat_driver_ros2
[![Licence](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![DOI](https://zenodo.org/badge/491930126.svg)](https://zenodo.org/badge/latestdoi/491930126)
[![Build](https://github.com/ICube-Robotics/ethercat_driver_ros2/actions/workflows/ci.yml/badge.svg)](https://github.com/ICube-Robotics/ethercat_driver_ros2/actions/workflows/ci.yml)

`ethercat_driver_ros2` 基于 [Linux 的 IgH EtherCAT 主站](https://etherlab.org/en/ethercat/)，为 [`ros2_control`](https://github.com/ros-controls/ros2_control) 提供接入 EtherCAT 模块的硬件接口。

<a id="about"></a>
## 简介

[EtherCAT](https://www.ethercat.org/default.htm) 是工业实时通信标准。本驱动通过参数文件描述 EtherCAT 从站模块，并根据配置组装 `ros2_control` 所需的硬件接口。安装、使用和插件开发见 [上游文档](https://ICube-Robotics.github.io/ethercat_driver_ros2/)。

<a id="acknowledgments"></a>
## 致谢

驱动的部分实现基于 [`SimplECAT`](https://bitbucket.org/bsoe/simplecat/src/master/)。

<a id="contacts"></a>
## 联系方式
![icube](https://icube.unistra.fr/fileadmin/templates/DUN/icube/images/logo.png)

[ICube 实验室](https://icube.unistra.fr), [斯特拉斯堡大学](https://www.unistra.fr/)，法国

__Manuel Yguel:__ [yguel@unistra.fr](mailto:yguel@unistra.fr)

__Laurent Barbé:__ [laurent.barbe@unistra.fr](mailto:laurent.barbe@unistra.fr)

__Philippe Zanne:__ [philippe.zanne@unistra.fr](mailto:philippe.zanne@unistra.fr)

__Maciej Bednarczyk:__ [m.bednarczyk@unistra.fr](mailto:m.bednarczyk@unistra.fr), @github: [mcbed](https://github.com/mcbed)
