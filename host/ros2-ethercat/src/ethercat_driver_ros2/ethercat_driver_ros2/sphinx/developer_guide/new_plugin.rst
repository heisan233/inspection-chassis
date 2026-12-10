创建新设备驱动程序
============================

创建新设备驱动程序以配合 :code:`ethercat_driver_ros2` 相当容易。 如果您需要为一个特定的设备创建驱动程序, 或者为尚未支持的特定设备配置文件创建驱动程序, 您应该这样做。 如果您为设备配置文件创建驱动程序, 我们很乐意将软件包整合到此寄存器中 — 只需创建  PR。

做你该做的
-------------------

要为 EtherCAT 模块创建专用驱动程序, 您需要创建包含模块驱动程序插件的新软件包, 并注册它, 以便它能被调用。 :code:`ethercat_driver_ros2`.

怎样做?
------------

创建软件包
~~~~~~~~~~~~~~~~

Create a new package using the standard ros2 pkg commands. Make sure you add the following dependencies:

* :code:`ethercat_interface`
* :code:`pluginlib`

Create your plugin class
~~~~~~~~~~~~~~~~~~~~~~~~

被装入 :code:`ethercat_driver_ros2`,则新模块插件需要继承 :code:`EcSlave` 分类并执行其中的一些虚拟功能。要这样做,请在软件包中创建 :code:`src` 文件夹新文件 :code:`my_ec_device_driver.cpp`:

.. code-block:: cpp

  #include "ethercat_interface/ec_slave.hpp"

  namespace ethercat_plugins
  {

  class MyEcDeviceDriver : public ethercat_interface::EcSlave
  {
  public:
    MyEcDeviceDriver()
    : EcSlave(<vendor_id>, <product_id>) {}
    virtual ~MyEcDeviceDriver() {}
    // data processing method that will be called cyclically for every channel
    // the index corresponds to the values registered in domains_
    virtual void processData(size_t index, uint8_t * domain_address)
    {
      // Your process data logic goes here
    }
    virtual const ec_sync_info_t * syncs() {return &syncs_[0];}
    virtual size_t syncSize()
    {
      return sizeof(syncs_) / sizeof(ec_sync_info_t);
    }
    virtual const ec_pdo_entry_info_t * channels()
    {
      return channels_;
    }
    virtual void domains(DomainMap & domains) const
    {
      domains = domains_;
    }
    // configure the slave module with urdf parameters
    // and link ros2_control command and stat interface
    virtual bool setupSlave(
      std::unordered_map<std::string, std::string> slave_paramters,
      std::vector<double> * state_interface,
      std::vector<double> * command_interface)
    {
      state_interface_ptr_ = state_interface;
      command_interface_ptr_ = command_interface;
      paramters_ = slave_paramters;

      // Your module setup logic goes here

      return true;
    }

  private:
    // configure module channels
    ec_pdo_entry_info_t channels_[X] = {
      {<index>, <sub_index>, <type>},
    };
    // configure module pdos
    ec_pdo_info_t pdos_[X] = {
      {<index>, <nbr_channels>, <channel_ptr>},
    };
    // configure module syncs
    ec_sync_info_t syncs_[X] = {
      {<index>, <type>, <nbr_pdos>, <pdos_ptr>, <watchdog>},
      {0xff}
    };
    // configure module domain
    DomainMap domains_ = {
      {0, {0}} // index of channels that should call processData()
    };
  };

  }  // namespace ethercat_plugins

  #include <pluginlib/class_list_macros.hpp>

  PLUGINLIB_EXPORT_CLASS(ethercat_plugins::MyEcDeviceDriver, ethercat_interface::EcSlave)

Export your plugin
~~~~~~~~~~~~~~~~~~

In the package root directory create a plugin description file :code:`ethercat_plugins.xml` :

.. code-block:: xml

  <library path="ethercat_plugins">
    <class name="ethercat_plugins/MyEcDeviceDriver"
           type="ethercat_plugins::MyEcDeviceDriver"
           base_class_type="ethercat_interface::EcSlave">
      <description>Description of the device driver.</description>
    </class>
  </library>

Modify your :code:`CMakeLists.txt` file so that it looks like this:

.. code-block:: cmake

  cmake_minimum_required(VERSION 3.8)
  project(<your_package>)

  if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    add_compile_options(-Wall -Wextra -Wpedantic)
  endif()

  # find dependencies
  find_package(ament_cmake REQUIRED)
  find_package(ament_cmake_ros REQUIRED)
  find_package(ethercat_interface REQUIRED)
  find_package(pluginlib REQUIRED)

  file(GLOB_RECURSE PLUGINS_SRC src/*.cpp)
  add_library(${PROJECT_NAME} ${PLUGINS_SRC})
  target_compile_features(${PROJECT_NAME} PUBLIC c_std_99 cxx_std_17)  # Require C99 and C++17
  target_include_directories(${PROJECT_NAME} PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>
  )
  ament_target_dependencies(
    ${PROJECT_NAME}
    "ethercat_interface"
    "pluginlib"
  )
  pluginlib_export_plugin_description_file(ethercat_interface ethercat_plugins.xml)
  install(
    DIRECTORY include/
    DESTINATION include
  )
  install(
    TARGETS ${PROJECT_NAME}
    EXPORT export_${PROJECT_NAME}
    ARCHIVE DESTINATION lib
    LIBRARY DESTINATION lib
    RUNTIME DESTINATION bin
  )
  ament_export_include_directories(
    include
  )
  ament_export_libraries(
    ethercat_plugins
  )
  ament_export_targets(
    export_${PROJECT_NAME}
  )
  ament_package()
