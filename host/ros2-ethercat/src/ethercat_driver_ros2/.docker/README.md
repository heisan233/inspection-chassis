<a id="ethercat-driver-ros2-docker-containers"></a>
# EtherCAT 驱动程序 ROS2 码头集装箱
提供用于开发目的的基本预配置的嵌入器容器。要使用该容器,请确保您有 [Docker](https://docs.docker.com/get-docker/) 已安装,然后构建和运行图像 :

```shell
$ docker build --tag ethercat_driver:humble --file .docker/Dockerfile .
$ docker run -it --privileged --network=host ethercat_driver:humble
```
