from glob import glob
import os

from setuptools import find_packages, setup

package_name = 'dalseogu_yolo_detector'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Dalseogu Demo Team',
    maintainer_email='dev@example.com',
    description='YOLO-based ROS2 image detector that publishes Dalseogu danger events.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'yolo_event_detector = '
            'dalseogu_yolo_detector.yolo_event_detector:main',
        ],
    },
)
