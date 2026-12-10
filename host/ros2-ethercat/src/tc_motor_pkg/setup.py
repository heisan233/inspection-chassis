#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from setuptools import setup, find_packages
import os
from glob import glob

package_name = 'tc_motor_pkg'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
        (os.path.join('share', package_name, 'config'), glob('config/*.yaml')),
        (os.path.join('share', package_name, 'description', 'config'), 
         glob('description/config/*')),
        (os.path.join('share', package_name, 'description', 'ros2_control'), 
         glob('description/ros2_control/*')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='lsx',
    maintainer_email='lsx@todo.todo',
    description='Motor drive package with lift control',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            # Existing nodes
            'lift_control_node = tc_motor_pkg.lift_control_node:main',
            'keyboard_control_node = tc_motor_pkg.keyboard_control_node:main',
            
            # New node - KINCO control via ROS2 Control interface
            'kinco_control_node = tc_motor_pkg.kinco_control_node:main',
            
            # New nodes for station control
            'station_control_node = tc_motor_pkg.station_control_node:main',
            'keyboard_input_node = tc_motor_pkg.keyboard_input_node:main',
        ],
    },
)