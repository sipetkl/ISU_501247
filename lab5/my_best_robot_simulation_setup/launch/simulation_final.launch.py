"""Start the Lab 5 world, robot, ROS interfaces and optional viewers."""

from pathlib import Path
from shlex import quote

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import Node
import xacro


def generate_launch_description():
    share = Path(get_package_share_directory('my_best_robot_simulation_setup'))
    ros_gz = Path(get_package_share_directory('ros_gz_sim'))
    gz_launch = PythonLaunchDescriptionSource(str(ros_gz / 'launch/gz_sim.launch.py'))
    world = quote(str(share / 'worlds/lab5.sdf'))
    robot_description = xacro.process_file(str(share / 'urdf/robot.urdf.xacro')).toxml()
    use_sim_time = {'use_sim_time': True}
    gui = LaunchConfiguration('gui')
    headless_rendering = LaunchConfiguration('headless_rendering')
    # Prefer GLX on a desktop. EGL is available for hosts without an X display.
    server_args = PythonExpression([
        "'' if '", gui, "'.lower() in ('true', '1') else ",
        "('-s --headless-rendering ' if '", headless_rendering,
        "'.lower() in ('true', '1') else '-s ')",
    ])

    return LaunchDescription([
        DeclareLaunchArgument('gui', default_value='true', choices=['true', 'false'], description='Show Gazebo GUI'),
        DeclareLaunchArgument('rviz', default_value='true', description='Show RViz'),
        DeclareLaunchArgument(
            'autonomy', default_value='true', description='Start the cone controller',
        ),
        DeclareLaunchArgument(
            'headless_rendering', default_value='false', choices=['true', 'false'],
            description='Use EGL rendering when the Gazebo GUI is disabled',
        ),
        IncludeLaunchDescription(
            gz_launch,
            launch_arguments={
                'gz_args': [server_args, f'-r {world}'],
                'on_exit_shutdown': 'true',
            }.items(),
        ),
        Node(
            package='robot_state_publisher',
            executable='robot_state_publisher',
            parameters=[use_sim_time, {'robot_description': robot_description}],
        ),
        Node(
            package='ros_gz_sim',
            executable='create',
            arguments=[
                '-world', 'lab5', '-topic', 'robot_description',
                '-name', 'lab5_robot', '-z', '0.004',
            ],
            output='screen',
        ),
        Node(
            package='ros_gz_bridge',
            executable='parameter_bridge',
            name='lab5_bridge',
            parameters=[{'config_file': str(share / 'config/bridge.yaml')}],
            output='screen',
        ),
        Node(
            package='my_best_robot_simulation_setup',
            executable='cone_controller',
            parameters=[use_sim_time],
            condition=IfCondition(LaunchConfiguration('autonomy')),
            output='screen',
        ),
        Node(
            package='rviz2',
            executable='rviz2',
            arguments=['-d', str(share / 'config/lab5.rviz')],
            parameters=[use_sim_time],
            condition=IfCondition(LaunchConfiguration('rviz')),
        ),
    ])
