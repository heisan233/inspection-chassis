<a id="installation"></a>
# 安装
***所需设置: Ubuntu  22.04   LTS***

<a id="1-installing-etherlab"></a>
## 1. 安装以太拉布
拟议的发展以 [IgH EtherCAT 主站](https://etherlab.org/en/ethercat/)安装步骤摘要如下:
- 安装所需工具 :
  ```shell
  $ sudo apt-get update
  $ sudo apt-get upgrade
  $ sudo apt-get install git autoconf libtool pkg-config make build-essential net-tools
  ```
- EtherCAT大师的设置来源 :
  ```shell
  $ git clone https://gitlab.com/etherlab.org/ethercat.git
  $ cd ethercat
  $ git checkout stable-1.5
  $ sudo rm /usr/bin/ethercat
  $ sudo rm /etc/init.d/ethercat
  $ ./bootstrap  # to create the configure script
  ```
- 配置、构建和安装 libs 和内核 模块 :
  ```shell
  $ ./configure --prefix=/usr/local/etherlab  --disable-8139too --disable-eoe --enable-generic

  $ make all modules
  $ sudo make modules_install install
  $ sudo depmod
  ```
  **NOTE**: 每次更新Linux内核时都需要这个步骤.
- 配置系统 :
  ```shell
  $ sudo ln -s /usr/local/etherlab/bin/ethercat /usr/bin/
  $ sudo ln -s /usr/local/etherlab/etc/init.d/ethercat /etc/init.d/ethercat
  $ sudo mkdir -p /etc/sysconfig
  $ sudo cp /usr/local/etherlab/etc/sysconfig/ethercat /etc/sysconfig/ethercat
  ```
- 创建新 `udev` rule:
  ```shell
  $ sudo gedit /etc/udev/rules.d/99-EtherCAT.rules
  ```
  containing:
  ```shell
  KERNEL=="EtherCAT[0-9]*", MODE="0664"
  ```

- 配置EtherCAT的网络适配器 :

  ```shell
  $ sudo gedit /etc/sysconfig/ethercat
  ```
   在配置文件中指定要使用的网络卡及其驱动程序 mac 地址
  ```shell
  MASTER0_DEVICE="ff:ff:ff:ff:ff:ff"  # mac address
  DEVICE_MODULES="generic"
  ```

 现在你可以开始EtherCAT大师:
```shell
$ sudo /etc/init.d/ethercat start
```
 它应该打印
```shell
Starting EtherCAT master 1.5.2  done
```

 您可以检查连接的奴隶 :
```shell
$ ethercat slaves
```
 它应印刷连接的奴隶装置的信息:
```shell
<id>  <alias>:<position>  <device_state>  +  <device_name>
```
Example:
```shell
0  0:0  PREOP  +  <device_0_name>
0  0:1  PREOP  +  <device_1_name>
```

<a id="2-building-ethercat_driver_ros2"></a>
## 2. 大楼 `ethercat_driver_ros2`
1.  Install `ros2` 软件包。当前开发基于 `ros2 humble`1. 说明安装步骤 [here](https://docs.ros.org/en/humble/Installation.html).
2. 源代码 `ros2` environment:
    ```shell
    source /opt/ros/humble/setup.bash
    ```
    **NOTE**: ROS2 环境需要成为每个使用过的终端的源。如果只使用一个分布的 ros2 ,则可以添加到 `~/.bashrc` file.
3. Install `colcon` 及其扩展 :
    ```shell
    sudo apt install python3-colcon-common-extensions
     ```
3. 创建新的 ros2 工作空间 :
    ```shell
    mkdir ~/ros2_ws/src
    ```
4. 绘制相关软件包,安装依赖性,编译,并使用下列方法源源工作空间:
    ```shell
    cd ~/ros2_ws
    git clone https://github.com/ICube-Robotics/ethercat_driver_ros2.git src/ethercat_driver_ros2
    rosdep install --ignore-src --from-paths . -y -r
    colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release --symlink-install
    source install/setup.bash
    ```
