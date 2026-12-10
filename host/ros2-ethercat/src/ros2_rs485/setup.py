from setuptools import find_packages, setup

package_name = 'ros2_rs485'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools', 'my_custom_message'],
    zip_safe=True,
    maintainer='forlinx',
    maintainer_email='forlinx@todo.todo',
    description='TODO: Package description',
    license='TODO: License declaration',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': ['rs485_interface_node = ros2_rs485.rs485_interface_node:main',
        ],
    },
)
