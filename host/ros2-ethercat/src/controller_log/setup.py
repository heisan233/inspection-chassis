from setuptools import setup

package_name = 'controller_log'  # 包名改为controller_log

setup(
    name=package_name,
    version='0.0.0',
    packages=[package_name],  # 对应代码目录名
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='你的名字',
    maintainer_email='你的邮箱@example.com',
    description='控制器日志记录节点（带文件存储和容量限制）',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            # 格式："启动命令 = 包名.节点文件名:主函数"
            'controller_logger = controller_log.log_node:main',
        ],
    },
)
