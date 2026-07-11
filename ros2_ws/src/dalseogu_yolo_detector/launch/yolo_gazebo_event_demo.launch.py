"""Launch Gazebo camera demo plus YOLO event detector."""

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    """Build Gazebo + YOLO launch graph without starting FastAPI or bridge."""
    gazebo_demo_share = get_package_share_directory('dalseogu_gazebo_demo')
    gazebo_demo_launch = (
        f'{gazebo_demo_share}/launch/gazebo_event_demo.launch.py'
    )

    arguments = [
        DeclareLaunchArgument('gui', default_value='true'),
        DeclareLaunchArgument(
            'model_path',
            default_value='/home/cho/Desktop/dalseogu/models/streetlight_best.pt',
        ),
        DeclareLaunchArgument('image_topic', default_value='/camera/front/image_raw'),
        DeclareLaunchArgument('event_topic', default_value='/robot/events'),
        DeclareLaunchArgument('target_classes', default_value='broken_streetlight'),
        DeclareLaunchArgument('confidence_threshold', default_value='0.10'),
        DeclareLaunchArgument('confirm_frames', default_value='2'),
        DeclareLaunchArgument('max_inference_hz', default_value='2.0'),
        DeclareLaunchArgument('event_type', default_value='LAMP_FAULT'),
        DeclareLaunchArgument('latitude', default_value='36.136694'),
        DeclareLaunchArgument('longitude', default_value='128.401667'),
        DeclareLaunchArgument('event_radius_meters', default_value='40.0'),
        DeclareLaunchArgument('source', default_value='GAZEBO_UGV_YOLO'),
        DeclareLaunchArgument('severity', default_value='MEDIUM'),
        DeclareLaunchArgument('cooldown_sec', default_value='30.0'),
        DeclareLaunchArgument('publish_once', default_value='true'),
        DeclareLaunchArgument('billboard_z', default_value='-1.5'),
    ]

    gazebo_demo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(gazebo_demo_launch),
        launch_arguments={
            'gui': LaunchConfiguration('gui'),
            'enable_zone_detector': 'false',
            'auto_drive': 'false',
            'hazard_x': '100.0',
            'hazard_y': '100.0',
            'billboard_x': '5.0',
            'billboard_y': '0.0',
            'billboard_z': LaunchConfiguration('billboard_z'),
        }.items(),
    )

    yolo_detector = Node(
        package='dalseogu_yolo_detector',
        executable='yolo_event_detector',
        name='yolo_event_detector',
        output='screen',
        parameters=[{
            'model_path': LaunchConfiguration('model_path'),
            'image_topic': LaunchConfiguration('image_topic'),
            'event_topic': LaunchConfiguration('event_topic'),
            'target_classes': LaunchConfiguration('target_classes'),
            'confidence_threshold': ParameterValue(
                LaunchConfiguration('confidence_threshold'), value_type=float
            ),
            'confirm_frames': ParameterValue(
                LaunchConfiguration('confirm_frames'), value_type=int
            ),
            'max_inference_hz': ParameterValue(
                LaunchConfiguration('max_inference_hz'), value_type=float
            ),
            'event_type': LaunchConfiguration('event_type'),
            'latitude': ParameterValue(
                LaunchConfiguration('latitude'), value_type=float
            ),
            'longitude': ParameterValue(
                LaunchConfiguration('longitude'), value_type=float
            ),
            'event_radius_meters': ParameterValue(
                LaunchConfiguration('event_radius_meters'), value_type=float
            ),
            'source': LaunchConfiguration('source'),
            'severity': LaunchConfiguration('severity'),
            'cooldown_sec': ParameterValue(
                LaunchConfiguration('cooldown_sec'), value_type=float
            ),
            'publish_once': ParameterValue(
                LaunchConfiguration('publish_once'), value_type=bool
            ),
        }],
    )

    return LaunchDescription(arguments + [gazebo_demo, yolo_detector])
