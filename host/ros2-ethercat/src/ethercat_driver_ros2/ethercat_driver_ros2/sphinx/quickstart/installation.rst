安装
===============================

**所需设置: Ubuntu  22.04   LTS**

安装以太Lab
-------------------
拟议的发展以 `IgH EtherCAT 主站 <https://etherlab.org/en/ethercat/>`_.
安装步骤摘要如下:

* 校验您能否运行未签名的内核模块

Etherlab是一个内核模块,默认不会签名.
要允许内核加载未签名的模块,需要禁用安全靴子.

验证是否启用了安全靴子( 您需要安装“ mokutil ” 的第一个) :
  .. code-block:: console

    $ sudo apt-get install mokutil
    $ mokutil --sb-state

它应该打印:
  .. code-block:: console

    SecureBoot disabled

如果打印出来:
  .. code-block:: console

    SecureBoot enabled

那你得去除安全靴子
为此:

  1. 重新启动您的计算机并输入 BIOS 设置。
  2.  在安全标签中, 禁用安全靴子。
  3. 保存并退出。

* 安装所需工具 :

  .. code-block:: console

    $ sudo apt-get update
    $ sudo apt-get upgrade
    $ sudo apt-get install git autoconf libtool pkg-config make build-essential net-tools

* EtherCAT 主站的设置来源 :

  .. code-block:: console

    $ git clone https://gitlab.com/etherlab.org/ethercat.git
    $ cd ethercat
    $ git checkout stable-1.5
    $ sudo rm /usr/bin/ethercat
    $ sudo rm /etc/init.d/ethercat
    $ ./bootstrap  # to create the configure script

* 配置、构建和安装 libs 和内核 模块 :

  .. code-block:: console

    $ ./configure --prefix=/usr/local/etherlab  --disable-8139too --disable-eoe --enable-generic

    $ make all modules
    $ sudo make modules_install install
    $ sudo depmod

* 配置系统 :

  .. code-block:: console

    $ sudo ln -s /usr/local/etherlab/bin/ethercat /usr/bin/
    $ sudo ln -s /usr/local/etherlab/etc/init.d/ethercat /etc/init.d/ethercat
    $ sudo mkdir -p /etc/sysconfig
    $ sudo cp /usr/local/etherlab/etc/sysconfig/ethercat /etc/sysconfig/ethercat

  .. note::

    Linux内核每次更新,都可能需要这4个步骤.
     在重做4步之前,可以尝试以下较轻的步数:  ⁇   ⁇   ⁇   ⁇   ⁇

     从步骤2(Setup源)进入克隆乙醚项目时的文件夹 do:

    .. code-block:: console

      cd ethercat
      sudo rm /usr/bin/ethercat /etc/init.d/ethercat
      ./bootstrap

    整体完成步骤3(配置,构建和安装.
     从第4步( 配置系统)

    .. code-block:: console

     sudo ln -s /usr/local/etherlab/bin/ethercat /usr/bin/
     sudo ln -s /usr/local/etherlab/etc/init.d/ethercat /etc/init.d/ethercat


* 创建新 :code:`udev` rule:

  .. code-block:: console

    $ sudo gedit /etc/udev/rules.d/99-EtherCAT.rules

  containing:

  .. code-block:: console

    KERNEL=="EtherCAT[0-9]*", MODE="0666"


* 配置EtherCAT的网络适配器 :

  .. code-block:: console

    $ sudo gedit /etc/sysconfig/ethercat

  在配置文件中指定 EtherCAT 网卡的 MAC 地址及驱动模块。

  .. code-block:: console

    MASTER0_DEVICE="ff:ff:ff:ff:ff:ff"  # mac address
    DEVICE_MODULES="generic"

现在,你可以开始EtherCAT 主站:

.. code-block:: console

  $ sudo /etc/init.d/ethercat start

它应该打印

.. code-block:: console

  Starting EtherCAT master 1.5.2  done


您可以检查连接的从站 :

.. code-block:: console

  $ ethercat slaves

它应显示已连接的从站装置的信息:

.. code-block:: console

  <id>  <alias>:<position>  <device_state>  +  <device_name>

Example:

.. code-block:: console

  0  0:0  PREOP  +  <device_0_name>
  0  0:1  PREOP  +  <device_1_name>

Building :code:`ethercat_driver_ros2`
-------------------------------------

1.  安装  ROS2  软件包。 当前开发基于 :code:`ros2 humble`。安装步骤在 `ROS2 Humble Documentation <https://docs.ros.org/en/humble/Installation.html>`_.
2. 源代码 ROS2`环境:

  .. code-block:: console

    source /opt/ros/humble/setup.bash

  .. note::  该 ROS2 环境需要成为每一个使用过的终端的源。 ROS2 中,可以添加到 :code:`~/.bashrc` file.

3. Install :code:`colcon` 及其扩展 :

  .. code-block:: console

    sudo apt install python3-colcon-common-extensions

4. 创建一个新的  ROS2  工作空间 :

  .. code-block:: console

    mkdir ~/ros2_ws/src

5. 绘制相关软件包,安装依赖性,编译,并使用下列方法源源工作空间:

  .. code-block:: console

    cd ~/ros2_ws
    git clone https://github.com/ICube-Robotics/ethercat_driver_ros2.git src/ethercat_driver_ros2
    rosdep install --ignore-src --from-paths . -y -r
    colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release --symlink-install
    source install/setup.bash
