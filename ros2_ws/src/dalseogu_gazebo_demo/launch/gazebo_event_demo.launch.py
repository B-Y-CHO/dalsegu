"""Launch Gazebo Classic, a local UGV, hazard marker, and event detector."""

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    """Build the complete self-contained Gazebo event demo launch graph."""
    package_share = get_package_share_directory('dalseogu_gazebo_demo')
    gazebo_share = get_package_share_directory('gazebo_ros')
    world_path = f'{package_share}/worlds/dalseogu_demo.world'
    ugv_path = f'{package_share}/models/dalseogu_ugv.sdf'
    marker_path = f'{package_share}/models/hazard_marker.sdf'
    billboard_path = (
        f'{package_share}/models/faulty_streetlight_billboard/model.sdf'
    )

    hazard_x = LaunchConfiguration('hazard_x')
    hazard_y = LaunchConfiguration('hazard_y')

    arguments = [
        DeclareLaunchArgument('gui', default_value='true'),
        DeclareLaunchArgument('event_topic', default_value='/robot/events'),
        DeclareLaunchArgument('cmd_vel_topic', default_value='/cmd_vel'),
        DeclareLaunchArgument('hazard_x', default_value='3.0'),
        DeclareLaunchArgument('hazard_y', default_value='0.0'),
        DeclareLaunchArgument('hazard_radius', default_value='0.75'),
        DeclareLaunchArgument('latitude', default_value='36.136694'),
        DeclareLaunchArgument('longitude', default_value='128.401667'),
        DeclareLaunchArgument('event_radius_meters', default_value='40.0'),
        DeclareLaunchArgument('event_type', default_value='LAMP_FAULT'),
        DeclareLaunchArgument('cooldown_sec', default_value='30.0'),
        DeclareLaunchArgument('publish_once', default_value='true'),
        DeclareLaunchArgument('enable_zone_detector', default_value='true'),
        DeclareLaunchArgument('auto_drive', default_value='true'),
        DeclareLaunchArgument('linear_speed', default_value='0.65'),
        DeclareLaunchArgument('billboard_x', default_value='5.0'),
        DeclareLaunchArgument('billboard_y', default_value='0.0'),
        DeclareLaunchArgument('billboard_z', default_value='0.0'),
    ]

    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            f'{gazebo_share}/launch/gazebo.launch.py'
        ),
        launch_arguments={
            'world': world_path,
            'gui': LaunchConfiguration('gui'),
            'verbose': 'false',
        }.items(),
    )
    spawn_ugv = Node(
        package='gazebo_ros',
        executable='spawn_entity.py',
        name='spawn_dalseogu_ugv',
        output='screen',
        arguments=[
            '-entity', 'dalseogu_ugv', '-file', ugv_path,
            '-x', '0.0', '-y', '0.0', '-z', '0.02',
        ],
    )
    spawn_marker = Node(
        package='gazebo_ros',
        executable='spawn_entity.py',
        name='spawn_hazard_marker',
        output='screen',
        arguments=[
            '-entity', 'hazard_zone_marker', '-file', marker_path,
            '-x', hazard_x, '-y', hazard_y, '-z', '0.0',
        ],
    )
    spawn_billboard = Node(
        package='gazebo_ros',
        executable='spawn_entity.py',
        name='spawn_faulty_streetlight_billboard',
        output='screen',
        arguments=[
            '-entity', 'faulty_streetlight_billboard',
            '-file', billboard_path,
            '-x', LaunchConfiguration('billboard_x'),
            '-y', LaunchConfiguration('billboard_y'),
            '-z', LaunchConfiguration('billboard_z'),
        ],
    )
    detector = Node(
        package='dalseogu_gazebo_demo',
        executable='danger_zone_detector',
        name='danger_zone_detector',
        output='screen',
        condition=IfCondition(LaunchConfiguration('enable_zone_detector')),
        parameters=[{
            'event_topic': LaunchConfiguration('event_topic'),
            'cmd_vel_topic': LaunchConfiguration('cmd_vel_topic'),
            'hazard_x': ParameterValue(hazard_x, value_type=float),
            'hazard_y': ParameterValue(hazard_y, value_type=float),
            'hazard_radius': ParameterValue(
                LaunchConfiguration('hazard_radius'), value_type=float
            ),
            'latitude': ParameterValue(
                LaunchConfiguration('latitude'), value_type=float
            ),
            'longitude': ParameterValue(
                LaunchConfiguration('longitude'), value_type=float
            ),
            'event_radius_meters': ParameterValue(
                LaunchConfiguration('event_radius_meters'), value_type=float
            ),
            'event_type': LaunchConfiguration('event_type'),
            'cooldown_sec': ParameterValue(
                LaunchConfiguration('cooldown_sec'), value_type=float
            ),
            'publish_once': ParameterValue(
                LaunchConfiguration('publish_once'), value_type=bool
            ),
            'auto_drive': ParameterValue(
                LaunchConfiguration('auto_drive'), value_type=bool
            ),
            'linear_speed': ParameterValue(
                LaunchConfiguration('linear_speed'), value_type=float
            ),
        }],
    )

    return LaunchDescription(
        arguments + [
            gazebo, spawn_ugv, spawn_marker, spawn_billboard, detector
        ]
    )
