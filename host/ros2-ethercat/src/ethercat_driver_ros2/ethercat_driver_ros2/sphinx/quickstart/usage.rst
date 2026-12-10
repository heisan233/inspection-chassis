使用方法
=====

启动 EtherCAT 主站
---------------------

先开始EtherCAT 主站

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

.. note::  如果没有显示任何内容或缺少一些从站模块,则意味着您的  EtherCAT 主站  配置不完善,或者您的现场总线 上的连接中断。

启动配置
--------------------

一旦EtherCAT 主站运行,您就可以继续启动您的配置包.

.. code-block:: console

  $ ros2 launch [package] [launchfile]
