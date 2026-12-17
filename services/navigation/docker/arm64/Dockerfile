ARG HUMBLE_IMAGE=ros2-humble-test-arm64:dev
FROM ${HUMBLE_IMAGE}

ARG DEBIAN_FRONTEND=noninteractive
RUN test "$(dpkg --print-architecture)" = arm64 \
    && apt-get -o Acquire::Retries=1 -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30 update \
    && apt-get -o Acquire::Retries=1 -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30 \
      install -y --no-install-recommends \
        build-essential cmake pkg-config \
        libapr1-dev libboost-filesystem-dev libboost-system-dev libeigen3-dev \
        libopen3d-dev libopencv-dev libpcl-dev libssl-dev libyaml-cpp-dev \
        ros-humble-ament-cmake-auto ros-humble-ament-cmake-gtest \
        ros-humble-cv-bridge ros-humble-image-transport \
        ros-humble-pcl-conversions ros-humble-pcl-ros \
        ros-humble-navigation2 ros-humble-nav2-bringup ros-humble-pointcloud-to-laserscan \
        ros-humble-rosidl-default-generators ros-humble-rviz2 \
        ros-humble-tf2-eigen ros-humble-tf2-sensor-msgs ros-humble-urdf \
    && rm -rf /var/lib/apt/lists/*

COPY Livox-SDK2-1.3.1.tar.gz /tmp/livox-sdk2.tar.gz
RUN echo '2e0f158cb1f473fe26bdacb9e292fbd31a2fba7f0177951818f95852a8920582  /tmp/livox-sdk2.tar.gz' | sha256sum -c - \
    && mkdir /tmp/livox-sdk2 \
    && tar -xzf /tmp/livox-sdk2.tar.gz -C /tmp/livox-sdk2 --strip-components=1 \
    && cmake -S /tmp/livox-sdk2 -B /tmp/livox-sdk2/build -DCMAKE_BUILD_TYPE=Release \
    && cmake --build /tmp/livox-sdk2/build --target livox_lidar_sdk_shared --parallel 2 \
    && install -m 0755 /tmp/livox-sdk2/build/sdk_core/liblivox_lidar_sdk_shared.so /usr/local/lib/ \
    && install -m 0644 /tmp/livox-sdk2/include/livox_lidar_api.h \
      /tmp/livox-sdk2/include/livox_lidar_def.h /tmp/livox-sdk2/include/livox_lidar_cfg.h /usr/local/include/ \
    && ldconfig \
    && rm -rf /tmp/livox-sdk2 /tmp/livox-sdk2.tar.gz

WORKDIR /ros2_ws
