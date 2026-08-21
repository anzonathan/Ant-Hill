from setuptools import setup, find_packages
import os
from glob import glob

package_name = 'hive_mind'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.py')),
        (os.path.join('share', package_name, 'worlds'), glob('simulation/gazebo/**/*.sdf', recursive=True)),
        (os.path.join('share', package_name, 'config'), glob('simulation/config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='hive_mind',
    maintainer_email='dev@hivemind.local',
    description='LLM-driven multi-agent orchestration for warehouse robotics',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'agent_node = src.ros2_nodes.agent_node:main',
            'hive_brain = src.ros2_nodes.hive_brain:main',
        ],
    },
)
