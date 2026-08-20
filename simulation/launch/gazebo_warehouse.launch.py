from launch import LaunchDescription
from launch_ros.actions import Node
from launch.actions import IncludeProcessDescription
from launch_ros import FindPackageShare
import os


def generate_launch_description():
    world_file = os.path.join(
        FindPackageShare('simulation').find('simulation'),
        'gazebo', 'warehouse_world', 'model.sdf'
    )

    gazebo = IncludeProcessDescription(
        'gazebo',
        arguments=['--verbose', '-s', 'libgazebo_ros_factory.so', world_file],
    )

    agent_nodes = []
    for i in range(1, 4):
        agent_nodes.append(
            Node(
                package='hive_mind',
                executable='agent_node',
                name=f'agent_{i}',
                arguments=[f'--agent_id', f'agent_{i}'],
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
