cmake_minimum_required(VERSION 3.8)
project(open3d_loc)

if(POLICY CMP0074)
        cmake_policy(SET CMP0074 NEW)
endif()

# Default to C++14
if(NOT CMAKE_CXX_STANDARD)
        set(CMAKE_CXX_STANDARD 14)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
        add_compile_options(-Wall -Wextra -Wpedantic -O3)
endif()

set(CMAKE_BUILD_TYPE "Release")

# Find dependencies
find_package(ament_cmake REQUIRED)
find_package(ament_cmake_gtest REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rclpy REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(tf2 REQUIRED)
find_package(tf2_ros REQUIRED)
find_package(tf2_geometry_msgs REQUIRED)
find_package(tf2_eigen REQUIRED)
find_package(tf2_sensor_msgs REQUIRED)
find_package(pcl_ros REQUIRED)
find_package(pcl_conversions REQUIRED)
find_package(cv_bridge REQUIRED)
find_package(image_transport REQUIRED)
find_package(urdf REQUIRED)

find_package(PkgConfig REQUIRED)
pkg_check_modules(YAMLCPP REQUIRED yaml-cpp)

find_package(PCL REQUIRED)
find_package(OpenCV REQUIRED)
find_package(Boost REQUIRED COMPONENTS filesystem system)

# Set Open3D path - modify this to your installation path
set(Open3D_DIR "/usr/local/lib/cmake/Open3D")
find_package(Open3D REQUIRED)

find_library(OPEN3D_LIBCXX_LIBRARY
        NAMES c++
        PATHS
        /usr/lib/x86_64-linux-gnu
        /usr/lib/llvm-14/lib
        /usr/lib/llvm-11/lib
)
find_library(OPEN3D_LIBCXXABI_LIBRARY
        NAMES c++abi
        PATHS
        /usr/lib/x86_64-linux-gnu
        /usr/lib/llvm-14/lib
        /usr/lib/llvm-11/lib
)

if(TARGET Open3D::3rdparty_filament)
        get_target_property(OPEN3D_FILAMENT_LINK_LIBS Open3D::3rdparty_filament INTERFACE_LINK_LIBRARIES)
        if(OPEN3D_FILAMENT_LINK_LIBS)
                if(OPEN3D_LIBCXX_LIBRARY)
                        string(REGEX REPLACE "/usr/lib/llvm-11/lib/libc\\+\\+\\.so(\\.1)?"
                                "${OPEN3D_LIBCXX_LIBRARY}"
                                OPEN3D_FILAMENT_LINK_LIBS "${OPEN3D_FILAMENT_LINK_LIBS}")
                endif()
                if(OPEN3D_LIBCXXABI_LIBRARY)
                        string(REGEX REPLACE "/usr/lib/llvm-11/lib/libc\\+\\+abi\\.so(\\.1)?"
                                "${OPEN3D_LIBCXXABI_LIBRARY}"
                                OPEN3D_FILAMENT_LINK_LIBS "${OPEN3D_FILAMENT_LINK_LIBS}")
                endif()
                set_target_properties(Open3D::3rdparty_filament PROPERTIES
                        INTERFACE_LINK_LIBRARIES "${OPEN3D_FILAMENT_LINK_LIBS}")
        endif()
endif()

include_directories(
        include
        ${Open3D_INCLUDE_DIRS}
        ${PCL_INCLUDE_DIRS}
        ${OpenCV_INCLUDE_DIRS}
        ${YAMLCPP_INCLUDE_DIRS}
)

# Build open3d_registration library
add_library(open3d_registration src/open3d_registration/open3d_registration.cpp)
target_link_libraries(open3d_registration ${Open3D_LIBRARIES})
ament_target_dependencies(open3d_registration
        rclcpp
        sensor_msgs
        geometry_msgs
)

# Build open3d_conversions library
add_library(open3d_conversions src/open3d_conversions/open3d_conversions.cpp)
target_link_libraries(open3d_conversions ${Open3D_LIBRARIES})
ament_target_dependencies(open3d_conversions
        rclcpp
        sensor_msgs
        geometry_msgs
        std_msgs
        tf2
        tf2_ros
        tf2_geometry_msgs
        tf2_eigen
        urdf
)

# Build global_localization_node
add_executable(global_localization_node src/global_localization.cpp)
target_link_libraries(global_localization_node
        ${Open3D_LIBRARIES}
        open3d_registration
        open3d_conversions
)
ament_target_dependencies(global_localization_node
        rclcpp
        std_msgs
        geometry_msgs
        nav_msgs
        sensor_msgs
        tf2
        tf2_ros
        tf2_geometry_msgs
        tf2_eigen
        pcl_ros
        pcl_conversions
)

# Install targets
install(TARGETS
        open3d_registration
        open3d_conversions
        ARCHIVE DESTINATION lib
        LIBRARY DESTINATION lib
        RUNTIME DESTINATION bin
)

install(TARGETS
        global_localization_node

        DESTINATION lib/${PROJECT_NAME}
)

# Install resource directories that actually exist in the source tree.
set(OPEN3D_LOC_SHARE_DIRS "")
foreach(dir launch config rviz_cfg)
        if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/${dir}")
                list(APPEND OPEN3D_LOC_SHARE_DIRS "${dir}")
        endif()
endforeach()

if(OPEN3D_LOC_SHARE_DIRS)
        install(DIRECTORY
                ${OPEN3D_LOC_SHARE_DIRS}
                DESTINATION share/${PROJECT_NAME}/
        )
endif()

# Install include directory
install(DIRECTORY include/
        DESTINATION include/${PROJECT_NAME}
)

if(BUILD_TESTING)
        find_package(ament_lint_auto REQUIRED)
        ament_lint_auto_find_test_dependencies()
        ament_add_gtest(interface_defaults_test
                test/interface_defaults_test.cpp
        )
        if(TARGET interface_defaults_test)
                target_include_directories(interface_defaults_test PUBLIC
                        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
                        $<INSTALL_INTERFACE:include>
                )
        endif()
        ament_add_gtest(update_guard_test
                test/update_guard_test.cpp
        )
        if(TARGET update_guard_test)
                target_include_directories(update_guard_test PUBLIC
                        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
                        $<INSTALL_INTERFACE:include>
                )
        endif()
        ament_add_gtest(open3d_registration_copy_test
                test/open3d_registration_copy_test.cpp
        )
        if(TARGET open3d_registration_copy_test)
                target_include_directories(open3d_registration_copy_test PUBLIC
                        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
                        $<INSTALL_INTERFACE:include>
                )
                target_link_libraries(open3d_registration_copy_test
                        open3d_registration
                        ${Open3D_LIBRARIES}
                )
        endif()
endif()

ament_package()
