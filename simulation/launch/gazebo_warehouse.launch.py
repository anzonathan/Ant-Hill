import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node
from launch.actions import ExecuteProcess


def generate_launch_description():
    pkg_dir = get_package_share_directory('hive_mind')
    world_file = os.path.join(pkg_dir, 'worlds', 'model.sdf')

    gazebo = ExecuteProcess(
        cmd=['gazebo', '--verbose', '-s', 'libgazebo_ros_factory.so', world_file],
        output='screen'
    )

    agent_nodes = []
    for i in range(1, 7):
        agent_nodes.append(
            Node(
                package='hive_mind',
                executable='agent_node',
                name=f'agent_{i}',
                arguments=[f'agent_{i}'],
                output='screen',
            )
        )

    return LaunchDescription([
        gazebo,
        Node(
            package='hive_mind',
            executable='hive_brain',
            name='hive_brain',
            output='screen',
        ),
        *agent_nodes,
    ])
